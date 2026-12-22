package vn.edu.sales.infrastructure.persistence.replica;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import org.springframework.jdbc.core.JdbcTemplate;

import java.time.Duration;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * Small connection pools used only for catalog reads and GTID probes, one to the primary and one to the replica.
 *
 * <p>They are deliberately not the application's main pool: when the primary dies, the main Hikari pool waits
 * up to its connection timeout ({@code DB_POOL_WAIT_MS}, 3 s) for a connection, too long for a catalog read that
 * the replica could answer. These pools give up after {@code connectTimeout}, so a read can move to the other
 * server at once. They are not Spring
 * {@code DataSource} beans, which would switch off Spring Boot's own DataSource auto-configuration.
 */
public class ReadReplicaConnections implements ReplicaFreshness.GtidProbe, AutoCloseable {
    private final HikariDataSource primary;
    private final HikariDataSource replica;
    private final JdbcTemplate primaryJdbc;
    private final JdbcTemplate replicaJdbc;
    private ScheduledExecutorService prober;

    public ReadReplicaConnections(String primaryUrl, String replicaUrl, String username, String password,
                                  Duration connectTimeout, Duration queryTimeout, int poolSize) {
        this.primary = pool("catalog-primary", primaryUrl, username, password, connectTimeout, poolSize);
        this.replica = pool("catalog-replica", replicaUrl, username, password, connectTimeout, poolSize);
        int timeoutSeconds = (int) Math.max(1, Math.ceil(queryTimeout.toMillis() / 1000.0));
        this.primaryJdbc = new JdbcTemplate(primary);
        this.primaryJdbc.setQueryTimeout(timeoutSeconds);
        this.replicaJdbc = new JdbcTemplate(replica);
        this.replicaJdbc.setQueryTimeout(timeoutSeconds);
    }

    private static HikariDataSource pool(String name, String url, String username, String password,
                                         Duration connectTimeout, int size) {
        HikariConfig config = new HikariConfig();
        config.setPoolName(name);
        config.setJdbcUrl(url);
        config.setUsername(username);
        config.setPassword(password);
        config.setMaximumPoolSize(size);
        config.setMinimumIdle(1);
        config.setConnectionTimeout(Math.max(250, connectTimeout.toMillis()));
        config.setValidationTimeout(Math.max(250, connectTimeout.toMillis()));
        config.setReadOnly(true);
        // Start even if a server is down right now; the freshness probe routes around it.
        config.setInitializationFailTimeout(-1);
        return new HikariDataSource(config);
    }

    public JdbcTemplate primaryJdbc() {
        return primaryJdbc;
    }

    public JdbcTemplate replicaJdbc() {
        return replicaJdbc;
    }

    /** Runs {@code freshness.probe()} every {@code interval} on a daemon thread until {@link #close()}. */
    public synchronized void startProbing(ReplicaFreshness freshness, Duration interval) {
        if (prober != null) return;
        prober = Executors.newSingleThreadScheduledExecutor(runnable -> {
            Thread thread = new Thread(runnable, "replica-freshness");
            thread.setDaemon(true);
            return thread;
        });
        prober.scheduleWithFixedDelay(freshness::probe, 0, interval.toMillis(), TimeUnit.MILLISECONDS);
    }

    @Override
    public String primaryExecuted() {
        return primaryJdbc.queryForObject("SELECT @@GLOBAL.gtid_executed", String.class);
    }

    @Override
    public List<Boolean> replicaContains(List<String> gtidSets) {
        if (gtidSets.isEmpty()) {
            replicaJdbc.queryForObject("SELECT 1", Integer.class);
            return Collections.emptyList();
        }
        String columns = String.join(", ", Collections.nCopies(gtidSets.size(), "GTID_SUBSET(?, @@GLOBAL.gtid_executed)"));
        return replicaJdbc.queryForObject("SELECT " + columns, (rs, row) -> {
            List<Boolean> result = new java.util.ArrayList<>(gtidSets.size());
            for (int i = 1; i <= gtidSets.size(); i++) result.add(rs.getInt(i) == 1);
            return result;
        }, gtidSets.toArray());
    }

    @Override
    public synchronized void close() {
        if (prober != null) prober.shutdownNow();
        primary.close();
        replica.close();
    }
}
