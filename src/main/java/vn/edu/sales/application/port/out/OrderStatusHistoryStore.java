package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.OrderActor;
import vn.edu.sales.domain.model.OrderStatus;

import java.time.LocalDateTime;
import java.util.List;

/** Audit trail of order status changes. Written in the same transaction as the change itself. */
public interface OrderStatusHistoryStore {
    void record(Long orderId, OrderStatus from, OrderStatus to, OrderActor actor, Long actorUserId, String reason);

    /** Oldest first. */
    List<Change> findByOrderId(Long orderId);

    /** @param from null for the entry that represents the order being placed */
    record Change(OrderStatus from, OrderStatus to, OrderActor actor, Long actorUserId, String reason,
                  LocalDateTime changedAt) {
    }
}
