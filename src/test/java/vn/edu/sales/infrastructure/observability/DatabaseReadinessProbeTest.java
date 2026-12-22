package vn.edu.sales.infrastructure.observability;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.boot.availability.ApplicationAvailabilityBean;
import org.springframework.boot.availability.AvailabilityChangeEvent;
import org.springframework.boot.availability.LivenessState;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.context.ApplicationEventPublisher;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

/** OBS-01, AC-2: readiness follows the background database check, liveness never does. */
class DatabaseReadinessProbeTest {
    private final ApplicationAvailabilityBean availability = new ApplicationAvailabilityBean();
    private final List<AvailabilityChangeEvent<?>> published = new ArrayList<>();
    private final ApplicationEventPublisher publisher = event -> {
        AvailabilityChangeEvent<?> change = (AvailabilityChangeEvent<?>) event;
        published.add(change);
        availability.onApplicationEvent(change);
    };
    private final CountDownLatch release = new CountDownLatch(1);
    private final AtomicInteger checks = new AtomicInteger();
    private DatabaseReadinessProbe probe;

    @BeforeEach
    void bootIsReady() {
        // What Spring Boot publishes once the application has started.
        AvailabilityChangeEvent.publish(publisher, this, LivenessState.CORRECT);
        AvailabilityChangeEvent.publish(publisher, this, ReadinessState.ACCEPTING_TRAFFIC);
        published.clear();
    }

    @AfterEach
    void stopProbe() {
        release.countDown();
        if (probe != null) probe.stop();
    }

    private DatabaseReadinessProbe probe(DatabaseReadinessProbe.Check check, Duration timeout) {
        probe = new DatabaseReadinessProbe(() -> {
            checks.incrementAndGet();
            return check.run();
        }, publisher, availability, Duration.ofHours(1), timeout);
        probe.activate();
        return probe;
    }

    @Test
    @DisplayName("AC-2: a failing check makes readiness REFUSING_TRAFFIC; liveness stays CORRECT")
    void failingCheckRefusesTraffic() {
        var registry = new SimpleMeterRegistry();
        var probe = probe(() -> {
            throw new IllegalStateException("connection refused");
        }, Duration.ofSeconds(1));
        probe.bindTo(registry);

        probe.probeOnce();

        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.REFUSING_TRAFFIC);
        assertThat(availability.getLivenessState()).isEqualTo(LivenessState.CORRECT);
        assertThat(published).allMatch(event -> event.getState() instanceof ReadinessState);
        assertThat(registry.get("store.db.reachable").gauge().value()).isZero();
        assertThat(registry.get("store.readiness").gauge().value()).isZero();
        assertThat(registry.get("store.db.probe").timer().count()).isEqualTo(1);
    }

    @Test
    @DisplayName("AC-2: a database that hangs is given up after the timeout, and no second check piles up")
    void hangingCheckTimesOutWithoutPilingUp() throws Exception {
        var probe = probe(() -> release.await(30, TimeUnit.SECONDS), Duration.ofMillis(200));

        long start = System.nanoTime();
        probe.probeOnce();
        long elapsedMillis = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start);
        probe.probeOnce();

        assertThat(elapsedMillis).isLessThan(1_000);
        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.REFUSING_TRAFFIC);
        assertThat(checks.get()).isEqualTo(1);
    }

    @Test
    @DisplayName("AC-2: once the database answers again readiness returns to ACCEPTING_TRAFFIC")
    void recoversWhenTheDatabaseAnswers() {
        AtomicBoolean up = new AtomicBoolean(false);
        var probe = probe(up::get, Duration.ofSeconds(1));

        probe.probeOnce();
        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.REFUSING_TRAFFIC);

        up.set(true);
        probe.probeOnce();
        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.ACCEPTING_TRAFFIC);
        assertThat(probe.reachable()).isTrue();
        assertThat(published).hasSize(2);
    }

    @Test
    @DisplayName("AC-5: a healthy database costs exactly one check per round and publishes nothing")
    void healthyRoundsPublishNothing() {
        var probe = probe(() -> true, Duration.ofSeconds(1));

        probe.probeOnce();
        probe.probeOnce();
        probe.probeOnce();

        assertThat(checks.get()).isEqualTo(3);
        assertThat(published).isEmpty();
        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.ACCEPTING_TRAFFIC);
    }

    @Test
    @DisplayName("After the context closes, a late result never declares the application ready again")
    void stoppedProbePublishesNothing() {
        AtomicBoolean up = new AtomicBoolean(false);
        var probe = probe(up::get, Duration.ofSeconds(1));
        probe.probeOnce();
        published.clear();

        probe.stop();
        up.set(true);
        probe.probeOnce();

        assertThat(published).isEmpty();
        assertThat(availability.getReadinessState()).isEqualTo(ReadinessState.REFUSING_TRAFFIC);
    }
}
