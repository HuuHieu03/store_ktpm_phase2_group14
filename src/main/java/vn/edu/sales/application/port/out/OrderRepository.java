package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.Order;
import vn.edu.sales.domain.model.OrderStatus;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

public interface OrderRepository {
    Order save(Order order);
    Optional<Order> findById(Long id);
    List<Order> findAllByIds(List<Long> ids);
    Optional<Order> findByIdForUpdate(Long id);
    /** Empty when another transaction holds the order, instead of waiting for it. */
    Optional<Order> findByIdForUpdateSkipLocked(Long id);
    /** Oldest first, without locking. */
    List<Long> findPendingIdsCreatedBefore(LocalDateTime cutoff, int limit);
    int countPending(Long userId);
    List<Order> findAllByUserId(Long userId);
    List<Order> findAll(OrderStatus status);
}
