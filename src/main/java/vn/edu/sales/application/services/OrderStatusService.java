package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.*;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.OrderStateChangedException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;
import vn.edu.sales.domain.model.*;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.*;

/** Everything that moves an order to another status: customer cancel, admin updates, expiry of unconfirmed orders. */
public class OrderStatusService {
    private static final String CANCEL_NOTE = "Hủy đơn hàng";
    private static final String EXPIRED_NOTE = "Tự hủy do quá hạn giữ hàng";

    private final OrderRepository orderRepository;
    private final ProductRepository productRepository;
    private final UserRepository userRepository;
    private final TransactionRunner transactionRunner;
    private final InventoryStore inventory;
    private final OrderStatusHistoryStore history;
    private final FlashSaleStore sales;
    private final Duration timeout;

    public OrderStatusService(OrderRepository orderRepository, ProductRepository productRepository,
                              UserRepository userRepository, TransactionRunner transactionRunner,
                              InventoryStore inventory, OrderStatusHistoryStore history, FlashSaleStore sales, Duration timeout) {
        this.orderRepository = orderRepository;
        this.productRepository = productRepository;
        this.userRepository = userRepository;
        this.transactionRunner = transactionRunner;
        this.inventory = inventory;
        this.history = history;
        this.sales = sales;
        this.timeout = timeout;
    }

    /**
     * Cancelling is naturally idempotent: a customer who retries after losing the response gets the cancelled
     * order back instead of an error, and stock is restored only the first time.
     */
    public Order cancelMine(String customerEmail, Long id) {
        return transactionRunner.execute(timeout, () -> {
            // Same lock order as placing an order (user, order, product): the history row needs the user row too.
            User user = userRepository.findByEmailForUpdate(customerEmail.toLowerCase(Locale.ROOT))
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy khách hàng"));
            if (user.status() != UserStatus.ACTIVE)
                throw new BusinessConflictException("Tài khoản khách hàng không ở trạng thái hoạt động");
            Order order = orderRepository.findByIdForUpdate(id)
                    .filter(found -> found.userId().equals(user.id()))
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + id));
            if (order.status() == OrderStatus.CANCELLED) return order;
            if (order.status() != OrderStatus.PENDING)
                throw new BusinessConflictException("Khách hàng chỉ được hủy đơn đang PENDING");
            return moveLocked(order, OrderStatus.CANCELLED, OrderActor.CUSTOMER, user.id(), null);
        });
    }

    /**
     * @param expectedStatus the status the admin was looking at, or null to skip the check. If the order has
     *                       moved on since, the change is rejected instead of overwriting someone else's decision.
     */
    public Order changeStatus(String actorEmail, Long id, OrderStatus nextStatus, OrderStatus expectedStatus,
                              String reason) {
        return transactionRunner.execute(timeout, () -> {
            User actor = userRepository.findByEmail(actorEmail.toLowerCase(Locale.ROOT))
                    .filter(user -> user.role() == Role.ADMIN && user.status() == UserStatus.ACTIVE)
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy ADMIN đang hoạt động"));
            Order order = orderRepository.findByIdForUpdate(id)
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + id));
            // Before the expectedStatus check: two admins making the same decision is not a conflict.
            if (order.status() == nextStatus) return order;
            if (expectedStatus != null && order.status() != expectedStatus)
                throw new OrderStateChangedException("Đơn hàng đang ở trạng thái " + order.status() + ", không còn "
                        + expectedStatus + "; vui lòng tải lại trước khi thao tác");
            return moveLocked(order, nextStatus, OrderActor.ADMIN, actor.id(), reason);
        });
    }

    /** Orders still PENDING {@code age} after being placed, oldest first. Plain read: nothing is locked. */
    public List<Long> findStalePending(Duration age, int limit) {
        // Application clock on purpose: orders.created_at is written by the application, and the database
        // session may run in another time zone (compose.yaml: JDBC Asia/Bangkok, MySQL UTC).
        return orderRepository.findPendingIdsCreatedBefore(LocalDateTime.now().minus(age), limit);
    }

    /**
     * Cancels one stale order in its own transaction, so product locks are never held across orders (which
     * would break the ascending-id lock order that purchases rely on) and one bad order cannot undo the others.
     *
     * @return false when the order is being handled by someone else right now or is no longer PENDING
     */
    public boolean expire(Long id) {
        return transactionRunner.execute(timeout, () -> {
            Optional<Order> order = orderRepository.findByIdForUpdateSkipLocked(id)
                    .filter(locked -> locked.status() == OrderStatus.PENDING);
            order.ifPresent(pending ->
                    moveLocked(pending, OrderStatus.CANCELLED, OrderActor.SYSTEM, null, EXPIRED_NOTE));
            return order.isPresent();
        });
    }

    /** Starts with the order being placed, which comes from the order row itself. */
    public List<OrderStatusHistoryStore.Change> history(Long id) {
        Order order = orderRepository.findById(id)
                .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + id));
        List<OrderStatusHistoryStore.Change> changes = new ArrayList<>();
        changes.add(new OrderStatusHistoryStore.Change(null, OrderStatus.PENDING, OrderActor.CUSTOMER,
                order.userId(), null, order.createdAt()));
        changes.addAll(history.findByOrderId(id));
        return changes;
    }

    // The order row must already be locked.
    private Order moveLocked(Order order, OrderStatus next, OrderActor actor, Long actorUserId, String reason) {
        if (!order.status().canTransitionTo(next))
            throw new BusinessConflictException("Không thể chuyển trạng thái từ " + order.status() + " sang " + next);
        if (next == OrderStatus.CANCELLED)
            restoreStock(order, actorUserId, actor == OrderActor.SYSTEM ? EXPIRED_NOTE : CANCEL_NOTE);
        Order saved = orderRepository.save(order.withStatus(next));
        history.record(order.id(), order.status(), next, actor, actorUserId,
                reason == null || reason.isBlank() ? null : reason.trim());
        return saved;
    }

    // Same pattern as placing an order: atomic UPDATE per product in ascending id order, movement row right
    // after. The order row is already locked, so one order is never restored twice.
    private void restoreStock(Order order, Long actorUserId, String note) {
        for (OrderItem item : order.items().stream().sorted(Comparator.comparing(OrderItem::productId)).toList()) {
            int after = productRepository.increaseStock(item.productId(), item.quantity()).orElseThrow(() ->
                    new BusinessConflictException("Không thể hoàn kho sản phẩm: " + item.productId()
                            + " (không tồn tại hoặc tồn kho sau hoàn trả vượt giới hạn)"));
            inventory.record(item.productId(), order.id(), "SALE_REVERSAL", item.quantity(), after - item.quantity(),
                    after, order.orderCode() + "-REVERSAL-" + item.productId(), note, actorUserId);
        }
        sales.release(order.id());
    }
}
