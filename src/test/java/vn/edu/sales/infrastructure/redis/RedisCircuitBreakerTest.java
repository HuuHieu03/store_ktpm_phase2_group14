package vn.edu.sales.infrastructure.redis;

import org.junit.jupiter.api.Test;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker.State;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;

class RedisCircuitBreakerTest {

    private static final class MutableClock extends Clock {
        private final AtomicReference<Instant> current;

        MutableClock(Instant start) {
            this.current = new AtomicReference<>(start);
        }

        void advance(Duration duration) {
            current.updateAndGet(now -> now.plus(duration));
        }

        @Override
        public ZoneId getZone() {
            return ZoneId.of("UTC");
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return current.get();
        }
    }

    @Test
    void transitionsClosedToOpenToHalfOpenToClosed() {
        var clock = new MutableClock(Instant.parse("2026-12-21T00:00:00Z"));
        var breaker = new RedisCircuitBreaker(true, 3, Duration.ofSeconds(10), 2, clock);

        assertThat(breaker.state()).isEqualTo(State.CLOSED);

        // 2 failures followed by a success resets the consecutive failure counter
        assertThat(breaker.allowRequest()).isTrue();
        breaker.recordFailure(new RuntimeException("pool exhausted"));
        assertThat(breaker.allowRequest()).isTrue();
        breaker.recordFailure(new RuntimeException("pool exhausted"));
        assertThat(breaker.state()).isEqualTo(State.CLOSED);
        breaker.recordSuccess();

        // 3 consecutive failures trip the circuit to OPEN
        for (int i = 0; i < 3; i++) {
            assertThat(breaker.allowRequest()).isTrue();
            breaker.recordFailure(new RuntimeException("connection timeout"));
        }
        assertThat(breaker.state()).isEqualTo(State.OPEN);
        assertThat(breaker.stats().openTransitions()).isEqualTo(1L);

        // Requests short-circuit while OPEN
        assertThat(breaker.allowRequest()).isFalse();
        assertThat(breaker.allowRequest()).isFalse();
        assertThat(breaker.stats().shortCircuitedCount()).isEqualTo(2L);

        // After openDuration elapses, breaker enters HALF_OPEN and limits probes to halfOpenMaxCalls (2)
        clock.advance(Duration.ofSeconds(10));
        assertThat(breaker.state()).isEqualTo(State.HALF_OPEN);
        assertThat(breaker.allowRequest()).isTrue();
        assertThat(breaker.allowRequest()).isTrue();
        // 3rd concurrent probe is short-circuited
        assertThat(breaker.allowRequest()).isFalse();

        // Both probes succeed -> circuit transitions back to CLOSED
        breaker.recordSuccess();
        assertThat(breaker.state()).isEqualTo(State.HALF_OPEN);
        breaker.recordSuccess();
        assertThat(breaker.state()).isEqualTo(State.CLOSED);
        assertThat(breaker.allowRequest()).isTrue();
    }

    @Test
    void reOpensImmediatelyWhenHalfOpenProbeFails() {
        var clock = new MutableClock(Instant.parse("2026-12-21T00:00:00Z"));
        var breaker = new RedisCircuitBreaker(true, 2, Duration.ofSeconds(10), 2, clock);

        breaker.allowRequest();
        breaker.recordFailure(new RuntimeException("err-1"));
        breaker.allowRequest();
        breaker.recordFailure(new RuntimeException("err-2"));
        assertThat(breaker.state()).isEqualTo(State.OPEN);

        clock.advance(Duration.ofSeconds(10));
        assertThat(breaker.allowRequest()).isTrue();
        assertThat(breaker.state()).isEqualTo(State.HALF_OPEN);

        // Probe fails -> immediately back to OPEN with a fresh openDuration
        breaker.recordFailure(new RuntimeException("still down"));
        assertThat(breaker.state()).isEqualTo(State.OPEN);
        assertThat(breaker.stats().openTransitions()).isEqualTo(2L);
        assertThat(breaker.allowRequest()).isFalse();

        clock.advance(Duration.ofSeconds(9));
        assertThat(breaker.allowRequest()).isFalse();

        clock.advance(Duration.ofSeconds(1));
        assertThat(breaker.state()).isEqualTo(State.HALF_OPEN);
        assertThat(breaker.allowRequest()).isTrue();
    }

    @Test
    void disabledBreakerAlwaysAllowsRequests() {
        var clock = new MutableClock(Instant.parse("2026-12-21T00:00:00Z"));
        var breaker = new RedisCircuitBreaker(false, 1, Duration.ofSeconds(10), 1, clock);

        for (int i = 0; i < 5; i++) {
            assertThat(breaker.allowRequest()).isTrue();
            breaker.recordFailure(new RuntimeException("redis down"));
        }
        assertThat(breaker.state()).isEqualTo(State.CLOSED);
        assertThat(breaker.allowRequest()).isTrue();
    }

    @Test
    void snapshotExposesCompleteCircuitBreakerMetrics() {
        var start = Instant.parse("2026-12-21T00:00:00Z");
        var clock = new MutableClock(start);
        var breaker = new RedisCircuitBreaker(true, 2, Duration.ofSeconds(10), 1, clock);

        breaker.allowRequest();
        breaker.recordSuccess();
        breaker.allowRequest();
        breaker.recordFailure(new RuntimeException("pool exhausted"));
        breaker.allowRequest();
        breaker.recordFailure(new RuntimeException("connection timeout"));

        clock.advance(Duration.ofSeconds(4));
        assertThat(breaker.allowRequest()).isFalse();

        var snap = breaker.snapshot();
        assertThat(snap.enabled()).isTrue();
        assertThat(snap.state()).isEqualTo("OPEN");
        assertThat(snap.totalCalls()).isEqualTo(4L);
        assertThat(snap.successCount()).isEqualTo(1L);
        assertThat(snap.failureCount()).isEqualTo(2L);
        assertThat(snap.shortCircuitedCount()).isEqualTo(1L);
        assertThat(snap.halfOpenProbeCount()).isEqualTo(0L);
        assertThat(snap.failureRate()).isEqualTo(2.0 / 3.0);
        assertThat(snap.shortCircuitRatio()).isEqualTo(0.25);
        assertThat(snap.openTransitions()).isEqualTo(1L);
        assertThat(snap.totalOpenDurationMs()).isEqualTo(4_000L);
        assertThat(snap.lastFailureAt()).isEqualTo(start);
        assertThat(snap.lastFailureMessage()).isEqualTo("connection timeout");
        assertThat(snap.lastStateChangeAt()).isEqualTo(start);
    }
}
