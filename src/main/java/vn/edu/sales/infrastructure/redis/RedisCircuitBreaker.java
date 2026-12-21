package vn.edu.sales.infrastructure.redis;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.CircuitBreakerMetricsPort;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;

/**
 * Shared circuit breaker protecting all Redis operations (product cache, token revocation, auth rate limit).
 * <p>
 * State machine:
 * <ul>
 *   <li>{@link State#CLOSED}: requests flow to Redis normally; consecutive failures reaching {@code failureThreshold} trip to {@link State#OPEN}.</li>
 *   <li>{@link State#OPEN}: requests short-circuit immediately to fallback until {@code openDuration} elapses.</li>
 *   <li>{@link State#HALF_OPEN}: up to {@code halfOpenMaxCalls} probe requests are allowed; all succeeding closes the circuit, while any failure immediately re-opens it.</li>
 * </ul>
 */
@Component
public class RedisCircuitBreaker implements CircuitBreakerMetricsPort {
    private static final Logger log = LoggerFactory.getLogger(RedisCircuitBreaker.class);

    public enum State {
        CLOSED,
        OPEN,
        HALF_OPEN
    }

    private final boolean enabled;
    private final int failureThreshold;
    private final Duration openDuration;
    private final int halfOpenMaxCalls;
    private final Clock clock;

    private State state = State.CLOSED;
    private int consecutiveFailures = 0;
    private Instant openedAt = Instant.EPOCH;
    private Instant lastStateChangeAt;
    private Instant lastFailureAt;
    private String lastFailureMessage;
    private int halfOpenInFlight = 0;
    private int halfOpenSuccesses = 0;

    private long successCount = 0;
    private long failureCount = 0;
    private long shortCircuitedCount = 0;
    private long halfOpenProbeCount = 0;
    private long openTransitions = 0;
    private long accumulatedOpenDurationMs = 0;

    public RedisCircuitBreaker() {
        this(true, 5, Duration.ofSeconds(15), 3, Clock.systemUTC());
    }

    @Autowired
    public RedisCircuitBreaker(
            @Value("${app.redis.circuit-breaker.enabled:true}") boolean enabled,
            @Value("${app.redis.circuit-breaker.failure-threshold:5}") int failureThreshold,
            @Value("${app.redis.circuit-breaker.open-duration:15s}") Duration openDuration,
            @Value("${app.redis.circuit-breaker.half-open-max-calls:3}") int halfOpenMaxCalls) {
        this(enabled, failureThreshold, openDuration, halfOpenMaxCalls, Clock.systemUTC());
    }

    public RedisCircuitBreaker(
            boolean enabled,
            int failureThreshold,
            Duration openDuration,
            int halfOpenMaxCalls,
            Clock clock) {
        if (failureThreshold < 1) {
            throw new IllegalArgumentException("app.redis.circuit-breaker.failure-threshold must be >= 1");
        }
        if (openDuration == null || openDuration.isNegative() || openDuration.isZero()) {
            throw new IllegalArgumentException("app.redis.circuit-breaker.open-duration must be > 0");
        }
        if (halfOpenMaxCalls < 1) {
            throw new IllegalArgumentException("app.redis.circuit-breaker.half-open-max-calls must be >= 1");
        }
        this.enabled = enabled;
        this.failureThreshold = failureThreshold;
        this.openDuration = openDuration;
        this.halfOpenMaxCalls = halfOpenMaxCalls;
        this.clock = clock == null ? Clock.systemUTC() : clock;
        this.lastStateChangeAt = this.clock.instant();
    }

    public synchronized boolean allowRequest() {
        if (!enabled) {
            return true;
        }
        if (state == State.CLOSED) {
            return true;
        }
        if (state == State.OPEN) {
            Instant now = clock.instant();
            if (now.isBefore(openedAt.plus(openDuration))) {
                shortCircuitedCount++;
                return false;
            }
            accumulatedOpenDurationMs += Math.max(0L, Duration.between(openedAt, now).toMillis());
            state = State.HALF_OPEN;
            lastStateChangeAt = now;
            halfOpenInFlight = 0;
            halfOpenSuccesses = 0;
            log.info("Redis circuit breaker transitioned OPEN -> HALF_OPEN (probing up to {} calls)", halfOpenMaxCalls);
        }
        // state == State.HALF_OPEN
        if (halfOpenInFlight + halfOpenSuccesses < halfOpenMaxCalls) {
            halfOpenInFlight++;
            halfOpenProbeCount++;
            return true;
        }
        shortCircuitedCount++;
        return false;
    }

    public synchronized void recordSuccess() {
        successCount++;
        if (!enabled) {
            return;
        }
        if (state == State.CLOSED) {
            consecutiveFailures = 0;
        } else if (state == State.HALF_OPEN) {
            if (halfOpenInFlight > 0) {
                halfOpenInFlight--;
            }
            halfOpenSuccesses++;
            if (halfOpenSuccesses >= halfOpenMaxCalls) {
                state = State.CLOSED;
                lastStateChangeAt = clock.instant();
                consecutiveFailures = 0;
                halfOpenInFlight = 0;
                halfOpenSuccesses = 0;
                log.info("Redis circuit breaker transitioned HALF_OPEN -> CLOSED");
            }
        }
    }

    public synchronized void recordFailure(Throwable error) {
        failureCount++;
        lastFailureAt = clock.instant();
        lastFailureMessage = error != null ? error.getMessage() : "unknown";
        if (!enabled) {
            return;
        }
        if (state == State.CLOSED) {
            consecutiveFailures++;
            if (consecutiveFailures >= failureThreshold) {
                tripOpen(State.CLOSED, error);
            }
        } else if (state == State.HALF_OPEN) {
            if (halfOpenInFlight > 0) {
                halfOpenInFlight--;
            }
            tripOpen(State.HALF_OPEN, error);
        }
    }

    public synchronized State state() {
        if (enabled && state == State.OPEN && !clock.instant().isBefore(openedAt.plus(openDuration))) {
            return State.HALF_OPEN;
        }
        return state;
    }

    public synchronized CircuitStats stats() {
        return new CircuitStats(state(), failureCount, shortCircuitedCount, openTransitions);
    }

    @Override
    public synchronized Snapshot snapshot() {
        Instant now = clock.instant();
        State effectiveState = state();
        long openMs = accumulatedOpenDurationMs;
        if (enabled && state == State.OPEN) {
            long currentOpenMs = Math.max(0L, Duration.between(openedAt, now).toMillis());
            openMs += Math.min(currentOpenMs, openDuration.toMillis());
        }
        long totalCalls = successCount + failureCount + shortCircuitedCount;
        long attemptedCalls = successCount + failureCount;
        double failureRate = attemptedCalls == 0 ? 0.0 : (double) failureCount / attemptedCalls;
        double shortCircuitRatio = totalCalls == 0 ? 0.0 : (double) shortCircuitedCount / totalCalls;
        return new Snapshot(
                enabled,
                effectiveState.name(),
                totalCalls,
                successCount,
                failureCount,
                shortCircuitedCount,
                halfOpenProbeCount,
                failureRate,
                shortCircuitRatio,
                openTransitions,
                openMs,
                lastStateChangeAt,
                lastFailureAt,
                lastFailureMessage,
                failureThreshold,
                openDuration.toMillis(),
                halfOpenMaxCalls
        );
    }

    private void tripOpen(State from, Throwable error) {
        Instant now = clock.instant();
        state = State.OPEN;
        openedAt = now;
        lastStateChangeAt = now;
        consecutiveFailures = 0;
        halfOpenInFlight = 0;
        halfOpenSuccesses = 0;
        openTransitions++;
        log.warn("Redis circuit breaker transitioned {} -> OPEN for {} (cause: {})",
                from, openDuration, error != null ? error.getMessage() : "unknown");
    }

    public record CircuitStats(State state, long failureCount, long shortCircuitedCount, long openTransitions) {
    }
}
