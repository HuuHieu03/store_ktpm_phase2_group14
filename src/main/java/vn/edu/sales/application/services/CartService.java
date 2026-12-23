package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.CartStore;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.TransactionRunner;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;
import vn.edu.sales.domain.model.Order;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.domain.model.User;
import vn.edu.sales.domain.model.UserStatus;

import java.math.BigDecimal;
import java.util.List;
import java.util.Locale;
import java.util.Optional;

public class CartService {
    private final CartStore carts;
    private final UserRepository users;
    private final ProductRepository products;
    private final OrderService orders;
    private final FlashSaleService sales;
    private final TransactionRunner transactions;
    private final PurchaseLimits limits;

    public CartService(CartStore carts, UserRepository users, ProductRepository products,
                       OrderService orders, TransactionRunner transactions, FlashSaleService sales,
                       PurchaseLimits limits) {
        this.carts = carts;
        this.users = users;
        this.products = products;
        this.orders = orders;
        this.sales = sales;
        this.transactions = transactions;
        this.limits = limits;
    }

    public List<CartStore.Line> mine(String email) { return priced(customerId(email)); }

    private List<CartStore.Line> priced(Long userId) {
        var lines = carts.findByUser(userId);
        var offers = sales.current(lines.stream().map(CartStore.Line::productId).toList(), false);
        return lines.stream().map(line -> {
            var sale = offers.get(line.productId());
            return sale == null || sale.remaining() == 0 ? line : line.withSale(sale);
        }).toList();
    }

    public List<CartStore.Line> put(String email, Long productId, int quantity) {
        if (quantity < 1) throw new IllegalArgumentException("Số lượng phải lớn hơn 0");
        return transactions.execute(() -> {
            Long userId = lockedCustomerId(email);
            var product = products.findById(productId).filter(p -> p.status() == ProductStatus.ACTIVE)
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy sản phẩm: " + productId));
            if (quantity > product.stockQuantity())
                throw new BusinessConflictException("Số lượng vượt tồn kho hiện tại");
            var lines = carts.findByUser(userId);
            if (lines.size() >= limits.cartProducts() && lines.stream().noneMatch(l -> l.productId().equals(productId)))
                throw new BusinessConflictException("Giỏ hàng chỉ chứa tối đa " + limits.cartProducts()
                        + " loại sản phẩm");
            carts.put(userId, productId, quantity);
            return priced(userId);
        });
    }

    public void remove(String email, Long productId) { carts.remove(customerId(email), productId); }

    public void clear(String email) { carts.clear(customerId(email)); }

    public Order checkout(String email, String recipientName, String recipientPhone, String shippingAddress) {
        return checkout(email, null, recipientName, recipientPhone, shippingAddress).order();
    }

    /** Turns the cart into a PENDING order; a retry with the same Idempotency-Key returns that order. */
    public OrderService.Placement checkout(String email, String idempotencyKey, String recipientName,
                                           String recipientPhone, String shippingAddress) {
        return checkout(email, idempotencyKey, recipientName, recipientPhone, shippingAddress, null);
    }

    public OrderService.Placement checkout(String email, String idempotencyKey, String recipientName,
                                           String recipientPhone, String shippingAddress, BigDecimal expectedTotal) {
        String key = IdempotencyKeys.normalize(idempotencyKey);
        String hash = key == null ? null
                : IdempotencyKeys.fingerprint("CHECKOUT" + OrderService.quoteSuffix(expectedTotal), recipientName, recipientPhone, shippingAddress);
        try {
            Order order = transactions.execute(orders.placementTimeout(), () -> {
                Long userId = lockedCustomerId(email);
                // Claim BEFORE locking the cart. A duplicate that waited on the cart lock instead would find
                // the cart already emptied by the first request and answer "Giỏ hàng trống".
                orders.claimKey(userId, key, hash);
                List<CartStore.Line> lines = carts.findByUserForUpdate(userId);
                if (lines.isEmpty()) throw new BusinessConflictException("Giỏ hàng trống");
                Order created = orders.place(email, null, recipientName, recipientPhone, shippingAddress,
                        lines.stream().map(line -> new OrderService.CreateLine(line.productId(), line.quantity())).toList(),
                        expectedTotal).order();
                orders.attachKey(userId, key, created.id());
                carts.clear(userId);
                return created;
            });
            return new OrderService.Placement(order, false);
        } catch (DuplicateRequestException duplicate) {
            return orders.replay(duplicate);
        }
    }

    private Long customerId(String email) {
        return customerId(users.findByEmail(email.toLowerCase(Locale.ROOT)));
    }

    // Must be the first statement of the transaction, see UserRepository.
    private Long lockedCustomerId(String email) {
        return customerId(users.findByEmailForUpdate(email.toLowerCase(Locale.ROOT)));
    }

    private static Long customerId(Optional<User> found) {
        return found.filter(user -> user.role() == Role.CUSTOMER && user.status() == UserStatus.ACTIVE)
                .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy khách hàng đang hoạt động")).id();
    }
}
