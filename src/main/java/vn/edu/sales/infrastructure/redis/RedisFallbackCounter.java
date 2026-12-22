package vn.edu.sales.infrastructure.redis;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;

/**
 * Counts calls that ran a local substitute instead of Redis (OBS-01, O-7), per feature, split by why Redis was not
 * used: the call failed ({@code reason=error}) or {@link RedisCircuitBreaker} was open and skipped it
 * ({@code reason=circuit_open}). Both series exist from start-up, so a rate over the first fallback is not lost.
 */
public final class RedisFallbackCounter {
    private final Counter errors;
    private final Counter circuitOpen;

    public RedisFallbackCounter(MeterRegistry registry, String component) {
        this.errors = counter(registry, component, "error");
        this.circuitOpen = counter(registry, component, "circuit_open");
    }

    /** Redis was called and failed. */
    public void error() {
        errors.increment();
    }

    /** The circuit breaker was open, so Redis was not called. */
    public void circuitOpen() {
        circuitOpen.increment();
    }

    private static Counter counter(MeterRegistry registry, String component, String reason) {
        return Counter.builder("store.redis.fallback")
                .description("Calls that ran a local substitute instead of Redis")
                .tags("component", component, "reason", reason)
                .register(registry);
    }
}
