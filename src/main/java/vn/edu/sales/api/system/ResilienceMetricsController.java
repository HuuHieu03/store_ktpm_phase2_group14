package vn.edu.sales.api.system;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import vn.edu.sales.application.port.out.CircuitBreakerMetricsPort;

@RestController
@RequestMapping("/api/admin/metrics")
public class ResilienceMetricsController {
    private final CircuitBreakerMetricsPort redisCircuitBreakerMetrics;
    private final String instanceId;

    public ResilienceMetricsController(
            CircuitBreakerMetricsPort redisCircuitBreakerMetrics,
            @Value("${app.instance-id:local}") String instanceId) {
        this.redisCircuitBreakerMetrics = redisCircuitBreakerMetrics;
        this.instanceId = instanceId;
    }

    @GetMapping("/redis-circuit-breaker")
    public RedisCircuitBreakerMetricsResponse redisCircuitBreaker() {
        return new RedisCircuitBreakerMetricsResponse(instanceId, redisCircuitBreakerMetrics.snapshot());
    }

    public record RedisCircuitBreakerMetricsResponse(
            String instance,
            CircuitBreakerMetricsPort.Snapshot circuitBreaker
    ) {
    }
}
