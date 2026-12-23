package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.OrderRepository;
import vn.edu.sales.application.port.out.OrderSearchStore;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.domain.exception.ResourceNotFoundException;
import vn.edu.sales.domain.model.Order;
import vn.edu.sales.domain.model.OrderStatus;

import java.util.List;
import java.util.Locale;

/** Reading orders. Placing them is {@link OrderService}, changing their status {@link OrderStatusService}. */
public class OrderQueryService {
    private final OrderRepository orders;
    private final UserRepository users;
    private final OrderSearchStore searches;

    public OrderQueryService(OrderRepository orders, UserRepository users, OrderSearchStore searches) {
        this.orders = orders;
        this.users = users;
        this.searches = searches;
    }

    public OrderPage searchMine(String email, OrderStatus status, String code, int page, int size) {
        return search(activeUserId(email), status, code, page, size);
    }

    public OrderPage searchAll(OrderStatus status, String code, int page, int size) {
        return search(null, status, code, page, size);
    }

    public Order getMineById(String customerEmail, Long id) {
        Long userId = activeUserId(customerEmail);
        return orders.findById(id).filter(order -> order.userId().equals(userId))
                .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + id));
    }

    public Order getAdminById(Long id) {
        return orders.findById(id)
                .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + id));
    }

    private Long activeUserId(String email) {
        return OrderService.active(users.findByEmail(email.toLowerCase(Locale.ROOT))).id();
    }

    private OrderPage search(Long userId, OrderStatus status, String code, int page, int size) {
        if (page < 0 || size < 1 || size > 100)
            throw new IllegalArgumentException("page phải >= 0 và size trong khoảng 1-100");
        String normalizedCode = code == null ? "" : code.trim().toUpperCase(Locale.ROOT);
        if (normalizedCode.length() > 32) throw new IllegalArgumentException("Mã đơn hàng quá dài");
        OrderSearchStore.Result result = searches.search(userId, status, normalizedCode, page, size);
        List<Order> items = orders.findAllByIds(result.orderIds());
        int totalPages = (int) ((result.totalElements() + size - 1) / size);
        return new OrderPage(items, page, size, result.totalElements(), totalPages);
    }

    public record OrderPage(List<Order> items, int page, int size, long totalElements, int totalPages) {}
}
