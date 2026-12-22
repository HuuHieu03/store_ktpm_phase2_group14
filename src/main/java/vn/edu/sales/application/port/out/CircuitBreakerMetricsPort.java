package vn.edu.sales.application.port.out;

import java.time.Instant;

public interface CircuitBreakerMetricsPort {
    Snapshot snapshot();

    record Snapshot(
            boolean enabled,
            String state,
            long totalCalls,
            long successCount,
            long failureCount,
            long shortCircuitedCount,
            long halfOpenProbeCount,
            double failureRate,
            double shortCircuitRatio,
            long openTransitions,
            long totalOpenDurationMs,
            Instant lastStateChangeAt,
            Instant lastFailureAt,
            String lastFailureMessage,
            int failureThreshold,
            long openDurationMs,
            int halfOpenMaxCalls
    ) {
    }
}
