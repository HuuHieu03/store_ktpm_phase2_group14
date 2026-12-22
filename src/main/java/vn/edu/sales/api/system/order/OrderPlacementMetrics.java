package vn.edu.sales.api.system.order;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.services.OrderService;

/**
 * Counts order placements (spec OBS-01, O-8): new orders, and retries with the same Idempotency-Key that got the
 * earlier order back. Counted at the HTTP adapter so the application layer stays free of Micrometer.
 */
@Component
public class OrderPlacementMetrics {
    private final Counter created;
    private final Counter replayed;

    public OrderPlacementMetrics(MeterRegistry registry) {
        this.created = counter(registry, "created");
        this.replayed = counter(registry, "replayed");
    }

    void record(OrderService.Placement placement) {
        (placement.replayed() ? replayed : created).increment();
    }

    private static Counter counter(MeterRegistry registry, String result) {
        return Counter.builder("store.orders.placed")
                .description("Order placements: created, or replayed for a retry with the same Idempotency-Key")
                .tag("result", result)
                .register(registry);
    }
}
