package vn.edu.sales.infrastructure.observability;

import com.zaxxer.hikari.HikariDataSource;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import io.micrometer.core.instrument.binder.MeterBinder;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.jdbc.DataSourceProperties;
import org.springframework.boot.availability.ApplicationAvailability;
import org.springframework.boot.availability.AvailabilityChangeEvent;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.ContextClosedEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.Statement;
import java.time.Duration;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * Drives the readiness probe from a background database check (spec OBS-01, AC-2 and AC-5).
 * <p>
 * Every {@code app.health.db-probe-interval} it runs {@code SELECT 1} on a pool of its own (one connection) and
 * gives up after {@code app.health.db-probe-timeout}. A change of result is published as a {@link ReadinessState},
 * so {@code /actuator/health/readiness} answers from memory: asking it never touches the database, however many
 * tools ask and however slow the database is. The price is that an outage is seen up to one interval late.
 * <p>
 * The pool is separate from the application's so readiness answers "can the database be reached", not "is the
 * application pool busy": a saturated pool under load is shown by the Hikari metrics instead. Liveness is never
 * changed here; a slow database must not get the backend restarted.
 */
@Component
public class DatabaseReadinessProbe implements MeterBinder {
    private static final Logger log = LoggerFactory.getLogger(DatabaseReadinessProbe.class);

    /** One bounded round trip to the database; true when it answered. */
    @FunctionalInterface
    public interface Check {
        boolean run() throws Exception;
    }

    private final Check check;
    private final ApplicationEventPublisher publisher;
    private final ApplicationAvailability availability;
    private final Duration interval;
    private final Duration timeout;
    private final HikariDataSource pool;
    private final ExecutorService worker = Executors.newSingleThreadExecutor(daemon("readiness-probe-check"));
    private final ScheduledExecutorService scheduler =
            Executors.newSingleThreadScheduledExecutor(daemon("readiness-probe"));

    private volatile boolean reachable = true;
    private volatile boolean running;
    private volatile Timer probeTimer;
    private Future<Boolean> inFlight;

    @Autowired
    public DatabaseReadinessProbe(
            DataSourceProperties dataSource,
            ApplicationEventPublisher publisher,
            ApplicationAvailability availability,
            @Value("${app.health.db-probe-interval:5s}") Duration interval,
            @Value("${app.health.db-probe-timeout:2s}") Duration timeout) {
        this(ownPool(dataSource, timeout), publisher, availability, interval, timeout);
    }

    private DatabaseReadinessProbe(HikariDataSource pool, ApplicationEventPublisher publisher,
                                   ApplicationAvailability availability, Duration interval, Duration timeout) {
        this(selectOne(pool, timeout), pool, publisher, availability, interval, timeout);
    }

    DatabaseReadinessProbe(Check check, ApplicationEventPublisher publisher, ApplicationAvailability availability,
                           Duration interval, Duration timeout) {
        this(check, null, publisher, availability, interval, timeout);
    }

    private DatabaseReadinessProbe(Check check, HikariDataSource pool, ApplicationEventPublisher publisher,
                                   ApplicationAvailability availability, Duration interval, Duration timeout) {
        if (interval.isNegative() || interval.isZero()) {
            throw new IllegalArgumentException("app.health.db-probe-interval must be > 0");
        }
        if (timeout.isNegative() || timeout.isZero()) {
            throw new IllegalArgumentException("app.health.db-probe-timeout must be > 0");
        }
        this.check = check;
        this.pool = pool;
        this.publisher = publisher;
        this.availability = availability;
        this.interval = interval;
        this.timeout = timeout;
    }

    /** Starts after Spring Boot itself has declared the application ready to take traffic. */
    @EventListener(ApplicationReadyEvent.class)
    public void start() {
        activate();
        scheduler.scheduleWithFixedDelay(this::probeOnce, 0, interval.toMillis(), TimeUnit.MILLISECONDS);
    }

    /** Lets {@link #probeOnce()} publish results; tests call it to drive rounds by hand. */
    void activate() {
        running = true;
    }

    /** Stops before shutdown, so a late result cannot declare a closing application ready again. */
    @EventListener(ContextClosedEvent.class)
    public void stop() {
        running = false;
        scheduler.shutdownNow();
        worker.shutdownNow();
    }

    @PreDestroy
    void closePool() {
        stop();
        if (pool != null) pool.close();
    }

    /**
     * Runs one check, waiting at most {@code timeout}. A check still stuck from the previous round counts as a
     * failure and no second one is started, so a hung database never piles up probe threads.
     */
    synchronized void probeOnce() {
        if (!running) return;
        long start = System.nanoTime();
        boolean ok;
        if (inFlight != null && !inFlight.isDone()) {
            ok = false;
        } else {
            inFlight = worker.submit(check::run);
            try {
                ok = Boolean.TRUE.equals(inFlight.get(timeout.toMillis(), TimeUnit.MILLISECONDS));
            } catch (TimeoutException | ExecutionException exception) {
                ok = false;
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                return;
            }
        }
        Timer timer = probeTimer;
        if (timer != null) timer.record(System.nanoTime() - start, TimeUnit.NANOSECONDS);
        update(ok);
    }

    private void update(boolean ok) {
        if (ok == reachable || !running) return;
        reachable = ok;
        if (ok) {
            log.info("Database reachable again; readiness ACCEPTING_TRAFFIC");
        } else {
            log.warn("Database check failed or took longer than {}; readiness REFUSING_TRAFFIC", timeout);
        }
        AvailabilityChangeEvent.publish(publisher, this,
                ok ? ReadinessState.ACCEPTING_TRAFFIC : ReadinessState.REFUSING_TRAFFIC);
    }

    boolean reachable() {
        return reachable;
    }

    @Override
    public void bindTo(MeterRegistry registry) {
        Gauge.builder("store.db.reachable", this, probe -> probe.reachable ? 1 : 0)
                .description("1 when the last background database check succeeded in time")
                .register(registry);
        Gauge.builder("store.readiness", availability,
                        state -> state.getReadinessState() == ReadinessState.ACCEPTING_TRAFFIC ? 1 : 0)
                .description("1 while the backend accepts traffic (readiness probe UP)")
                .register(registry);
        probeTimer = Timer.builder("store.db.probe")
                .description("Duration of the background database check")
                .register(registry);
    }

    private static HikariDataSource ownPool(DataSourceProperties properties, Duration timeout) {
        HikariDataSource pool = properties.initializeDataSourceBuilder().type(HikariDataSource.class).build();
        long timeoutMillis = Math.max(250, timeout.toMillis());
        pool.setPoolName("readiness-probe");
        pool.setMaximumPoolSize(1);
        pool.setMinimumIdle(1);
        pool.setConnectionTimeout(timeoutMillis);
        pool.setValidationTimeout(Math.max(250, Math.min(1000, timeoutMillis - 1)));
        // Never fail startup because of the probe: the application pool already decides whether we start.
        pool.setInitializationFailTimeout(-1);
        return pool;
    }

    private static Check selectOne(DataSource dataSource, Duration timeout) {
        int querySeconds = (int) Math.max(1, timeout.toSeconds());
        return () -> {
            try (Connection connection = dataSource.getConnection();
                 Statement statement = connection.createStatement()) {
                statement.setQueryTimeout(querySeconds);
                try (ResultSet result = statement.executeQuery("SELECT 1")) {
                    return result.next();
                }
            }
        };
    }

    private static ThreadFactory daemon(String name) {
        return runnable -> {
            Thread thread = new Thread(runnable, name);
            thread.setDaemon(true);
            return thread;
        };
    }
}
