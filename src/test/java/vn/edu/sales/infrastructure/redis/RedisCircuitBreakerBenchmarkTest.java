package vn.edu.sales.infrastructure.redis;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import vn.edu.sales.application.port.out.CircuitBreakerMetricsPort;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.infrastructure.persistence.product.RedisProductCache;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.Callable;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Fault-injection quality & performance benchmark comparing RedisProductCache
 * under simulated Redis connection-pool exhaustion with Circuit Breaker OFF vs ON.
 */
class RedisCircuitBreakerBenchmarkTest {
    private static final int TOTAL_REQUESTS = 300;
    private static final int CONCURRENCY = 8;
    private static final long SIMULATED_REDIS_TIMEOUT_MS = 60L;
    private static final long SIMULATED_DB_FALLBACK_MS = 2L;

    @Test
    void circuitBreakerDramaticallyReducesTailLatencyUnderRedisPoolExhaustion() throws Exception {
        BenchmarkResult withoutCb = runScenario(false);
        BenchmarkResult withCb = runScenario(true);

        System.out.printf("%n=== Redis Circuit Breaker Fault-Injection Benchmark (%d reqs, %d threads, %dms Redis timeout) ===%n",
                TOTAL_REQUESTS, CONCURRENCY, SIMULATED_REDIS_TIMEOUT_MS);
        System.out.printf("%-10s | %8s | %8s | %8s | %8s | %8s | %8s | %7s | %6s | %9s%n",
                "Mode", "p50(ms)", "p95(ms)", "p99(ms)", "avg(ms)", "total(ms)", "RPS", "Failed", "ShortC", "State");
        printRow("CB OFF", withoutCb);
        printRow("CB ON", withCb);
        System.out.println();

        // All requests succeed via DB fallback in both scenarios
        assertThat(withoutCb.latenciesMs()).hasSize(TOTAL_REQUESTS);
        assertThat(withCb.latenciesMs()).hasSize(TOTAL_REQUESTS);

        // With CB ON: trips to OPEN, short-circuits most calls, and slashes p50/p95/avg latency
        assertThat(withCb.metrics().state()).isEqualTo("OPEN");
        assertThat(withCb.metrics().openTransitions()).isEqualTo(1L);
        assertThat(withCb.metrics().shortCircuitedCount()).isGreaterThanOrEqualTo(250L);
        assertThat(withCb.metrics().shortCircuitRatio()).isGreaterThanOrEqualTo(0.85);
        assertThat(withCb.p50Ms()).isLessThan(withoutCb.p50Ms() / 5.0);
        assertThat(withCb.p95Ms()).isLessThan(withoutCb.p95Ms() / 3.0);
        assertThat(withCb.rps()).isGreaterThan(withoutCb.rps() * 5.0);
    }

    @SuppressWarnings("unchecked")
    private BenchmarkResult runScenario(boolean circuitBreakerEnabled) throws Exception {
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        ValueOperations<String, String> values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);
        when(values.get(anyString())).thenAnswer(invocation -> {
            Thread.sleep(SIMULATED_REDIS_TIMEOUT_MS);
            throw new RuntimeException("Redis connection pool exhausted");
        });

        var breaker = new RedisCircuitBreaker(
                circuitBreakerEnabled,
                5,
                Duration.ofSeconds(15),
                3,
                Clock.systemUTC());
        var cache = new RedisProductCache(
                redis,
                new ObjectMapper(),
                Duration.ofSeconds(30),
                Duration.ofSeconds(10),
                breaker);

        Product fallbackProduct = new Product(
                1L, "SKU-1", "Benchmark Tea", "Desc",
                new BigDecimal("15.00"), 100, ProductStatus.ACTIVE, 0L);

        List<Double> latencies = Collections.synchronizedList(new ArrayList<>(TOTAL_REQUESTS));
        long wallStart = System.nanoTime();
        try (var pool = Executors.newFixedThreadPool(CONCURRENCY)) {
            List<Callable<Optional<Product>>> tasks = new ArrayList<>(TOTAL_REQUESTS);
            for (int i = 0; i < TOTAL_REQUESTS; i++) {
                tasks.add(() -> {
                    long start = System.nanoTime();
                    Optional<Product> result = cache.getOrLoadDetail(1L, () -> {
                        try {
                            Thread.sleep(SIMULATED_DB_FALLBACK_MS);
                        } catch (InterruptedException e) {
                            Thread.currentThread().interrupt();
                        }
                        return Optional.of(fallbackProduct);
                    });
                    latencies.add((System.nanoTime() - start) / 1_000_000.0);
                    return result;
                });
            }
            List<Future<Optional<Product>>> futures = pool.invokeAll(tasks);
            for (Future<Optional<Product>> f : futures) {
                assertThat(f.get()).contains(fallbackProduct);
            }
        }
        double totalMs = (System.nanoTime() - wallStart) / 1_000_000.0;
        List<Double> sorted = new ArrayList<>(latencies);
        Collections.sort(sorted);

        double avg = sorted.stream().mapToDouble(Double::doubleValue).average().orElse(0.0);
        double rps = TOTAL_REQUESTS / Math.max(totalMs / 1000.0, 0.001);
        return new BenchmarkResult(
                sorted,
                percentile(sorted, 50),
                percentile(sorted, 95),
                percentile(sorted, 99),
                avg,
                totalMs,
                rps,
                breaker.snapshot());
    }

    private static double percentile(List<Double> sorted, double pct) {
        int idx = (int) Math.round((pct / 100.0) * (sorted.size() - 1));
        return sorted.get(Math.max(0, Math.min(sorted.size() - 1, idx)));
    }

    private static void printRow(String mode, BenchmarkResult r) {
        System.out.printf("%-10s | %8.2f | %8.2f | %8.2f | %8.2f | %9.2f | %8.1f | %7d | %6d | %9s%n",
                mode, r.p50Ms(), r.p95Ms(), r.p99Ms(), r.avgMs(), r.totalMs(), r.rps(),
                r.metrics().failureCount(), r.metrics().shortCircuitedCount(), r.metrics().state());
    }

    private record BenchmarkResult(
            List<Double> latenciesMs,
            double p50Ms,
            double p95Ms,
            double p99Ms,
            double avgMs,
            double totalMs,
            double rps,
            CircuitBreakerMetricsPort.Snapshot metrics
    ) {
    }
}
