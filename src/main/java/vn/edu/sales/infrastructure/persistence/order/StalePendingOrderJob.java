package vn.edu.sales.infrastructure.persistence.order;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.services.OrderStatusService;

import java.time.Duration;

/**
 * Gives back stock held by orders nobody confirmed. Off by default (app.order.expiry.enabled). Every backend may
 * run it at once: SKIP LOCKED makes them take different orders instead of waiting for each other.
 */
@Component
@ConditionalOnProperty(name = "app.order.expiry.enabled", havingValue = "true")
public class StalePendingOrderJob {
    private static final Logger log = LoggerFactory.getLogger(StalePendingOrderJob.class);
    private final OrderStatusService orders;
    private final Duration pendingTtl;
    private final int batchSize;

    public StalePendingOrderJob(OrderStatusService orders,
                                @Value("${app.order.expiry.pending-ttl:30m}") Duration pendingTtl,
                                @Value("${app.order.expiry.batch-size:50}") int batchSize) {
        this.orders = orders;
        this.pendingTtl = pendingTtl;
        this.batchSize = batchSize;
    }

    @Scheduled(initialDelayString = "${app.order.expiry.interval:PT1M}",
            fixedDelayString = "${app.order.expiry.interval:PT1M}")
    public void cancelStaleOrders() {
        int cancelled = 0;
        for (Long id : orders.findStalePending(pendingTtl, batchSize)) {
            try {
                if (orders.expire(id)) cancelled++;
            } catch (RuntimeException failure) {
                // Keep going: one order that cannot be cancelled must not block the ones after it.
                log.warn("Could not expire order {}: {}", id, failure.toString());
            }
        }
        if (cancelled > 0) log.info("Cancelled {} orders left PENDING longer than {}", cancelled, pendingTtl);
    }
}
