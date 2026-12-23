package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.*;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.IdempotencyKeyReusedException;
import vn.edu.sales.domain.exception.RequestInProgressException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;
import vn.edu.sales.domain.model.*;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.*;
import java.util.function.Function;
import java.util.stream.Collectors;

public class OrderService {
    private static final String IN_PROGRESS =
            "Yêu cầu với Idempotency-Key này đang được xử lý; vui lòng gửi lại sau";

    private final OrderRepository orderRepository;
    private final ProductRepository productRepository;
    private final UserRepository userRepository;
    private final TransactionRunner transactionRunner;
    private final InventoryStore inventory;
    private final IdempotencyStore idempotency;
    private final FlashSaleService sales;
    private final PriceCalculator prices;
    private final Duration placementTimeout;
    private final PurchaseLimits limits;

    public OrderService(OrderRepository orderRepository, ProductRepository productRepository,
                        UserRepository userRepository, TransactionRunner transactionRunner,
                        InventoryStore inventory, IdempotencyStore idempotency, FlashSaleService sales,
                        PriceCalculator prices, Duration placementTimeout, PurchaseLimits limits) {
        this.orderRepository = orderRepository;
        this.productRepository = productRepository;
        this.userRepository = userRepository;
        this.transactionRunner = transactionRunner;
        this.inventory = inventory;
        this.idempotency = idempotency;
        this.sales = sales;
        this.prices = prices;
        this.placementTimeout = placementTimeout;
        this.limits = limits;
    }

    public Order create(String customerEmail, String recipientName, String recipientPhone,
                        String shippingAddress, List<CreateLine> lines) {
        return place(customerEmail, null, recipientName, recipientPhone, shippingAddress, lines).order();
    }

    /**
     * Places an order. With an Idempotency-Key, a retry of the same request returns the order created the
     * first time ({@code replayed = true}) instead of creating a second one and decreasing stock twice.
     */
    public Placement place(String customerEmail, String idempotencyKey, String recipientName, String recipientPhone,
                           String shippingAddress, List<CreateLine> lines) {
        return place(customerEmail, idempotencyKey, recipientName, recipientPhone, shippingAddress, lines, null);
    }

    public Placement place(String customerEmail, String idempotencyKey, String recipientName, String recipientPhone,
                           String shippingAddress, List<CreateLine> lines, BigDecimal expectedTotal) {
        if (lines == null || lines.isEmpty()) throw new IllegalArgumentException("Đơn hàng phải có sản phẩm");
        if (lines.stream().anyMatch(line -> line == null || line.productId() == null || line.quantity() < 1))
            throw new IllegalArgumentException("Sản phẩm và số lượng trong đơn hàng không hợp lệ");
        Set<Long> uniqueIds = lines.stream().map(CreateLine::productId).collect(Collectors.toSet());
        if (uniqueIds.size() != lines.size()) throw new IllegalArgumentException("Không được lặp sản phẩm trong đơn hàng");
        String key = IdempotencyKeys.normalize(idempotencyKey);
        String hash = key == null ? null : orderFingerprint(recipientName, recipientPhone, shippingAddress, lines, expectedTotal);

        try {
            Order order = transactionRunner.execute(placementTimeout, () -> {
                // First statement of the transaction: one customer's orders are placed one after another, so
                // simultaneous requests cannot slip past the limits checked below.
                User user = active(userRepository.findByEmailForUpdate(customerEmail.toLowerCase(Locale.ROOT)));
                claimKey(user.id(), key, hash);
                Order saved = placeLocked(user, recipientName, recipientPhone, shippingAddress, lines, expectedTotal);
                attachKey(user.id(), key, saved.id());
                return saved;
            });
            return new Placement(order, false);
        } catch (DuplicateRequestException duplicate) {
            return replay(duplicate);
        }
    }

    // Must run inside the order transaction, before any stock is touched: the key row is the lock that makes
    // a concurrent duplicate wait, and it is rolled back together with the order if anything fails.
    void claimKey(Long userId, String key, String requestHash) {
        if (key != null && !idempotency.claim(userId, key, requestHash))
            throw new DuplicateRequestException(userId, key, requestHash);
    }

    void attachKey(Long userId, String key, Long orderId) {
        if (key != null) idempotency.attachOrder(userId, key, orderId);
    }

    Duration placementTimeout() {
        return placementTimeout;
    }

    // Called after the transaction has ended, so these reads see what the first request committed.
    Placement replay(DuplicateRequestException duplicate) {
        IdempotencyStore.Entry entry = idempotency.find(duplicate.userId(), duplicate.key())
                .orElseThrow(() -> new RequestInProgressException(IN_PROGRESS));
        if (!entry.requestHash().equals(duplicate.requestHash()))
            throw new IdempotencyKeyReusedException("Idempotency-Key này đã được dùng cho một yêu cầu khác; hãy tạo key mới");
        if (entry.orderId() == null) throw new RequestInProgressException(IN_PROGRESS);
        Order original = orderRepository.findById(entry.orderId())
                .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy đơn hàng: " + entry.orderId()));
        return new Placement(original, true);
    }

    private static String orderFingerprint(String recipientName, String recipientPhone, String shippingAddress,
                                           List<CreateLine> lines, BigDecimal expectedTotal) {
        String items = lines.stream().sorted(Comparator.comparing(CreateLine::productId))
                .map(line -> line.productId() + "x" + line.quantity()).collect(Collectors.joining(","));
        return IdempotencyKeys.fingerprint("ORDER", recipientName, recipientPhone, shippingAddress,
                items + quoteSuffix(expectedTotal));
    }

    static String quoteSuffix(BigDecimal total) {
        return total == null ? "" : "|total=" + total.stripTrailingZeros().toPlainString();
    }

    private Order placeLocked(User user, String recipientName, String recipientPhone, String shippingAddress,
                              List<CreateLine> lines, BigDecimal expectedTotal) {
        if (orderRepository.countPending(user.id()) >= limits.pendingOrders())
            throw new BusinessConflictException("Bạn đang có " + limits.pendingOrders()
                    + " đơn chờ xác nhận. Vui lòng chờ cửa hàng xác nhận hoặc hủy bớt đơn trước khi đặt thêm.");

        List<Long> ids = lines.stream().map(CreateLine::productId).distinct().sorted().toList();
        // Plain read: the stock check here is only a fast fail, decreaseStock below is the real guard.
        Map<Long, Product> products = productRepository.findAllByIds(ids).stream()
                .collect(Collectors.toMap(Product::id, Function.identity()));

        for (CreateLine line : lines) {
            if (line.quantity() <= 0) throw new IllegalArgumentException("Số lượng phải lớn hơn 0");
            Product product = products.get(line.productId());
            if (product == null || product.status() != ProductStatus.ACTIVE) {
                throw new ResourceNotFoundException("Không tìm thấy sản phẩm: " + line.productId());
            }
            if (product.stockQuantity() < line.quantity()) {
                throw new BusinessConflictException("Không đủ tồn kho cho sản phẩm: " + product.name());
            }
        }

        // Decrease stock BEFORE inserting order_items. On InnoDB the order_items -> products foreign key
        // check takes a shared lock on the product row; if every buyer inserts first and then tries to
        // upgrade to the UPDATE's exclusive lock, they deadlock on a hot SKU (Kaggle run 20261122T090451Z:
        // 82-88% of orders rolled back). Taking the exclusive lock first makes the FK check free.
        // Ascending id order so two multi-product orders cannot deadlock on each other's rows.
        Map<Long, Integer> stockAfter = new HashMap<>();
        for (CreateLine line : lines.stream().sorted(Comparator.comparing(CreateLine::productId)).toList()) {
            Product product = products.get(line.productId());
            int after = productRepository.decreaseStock(product.id(), line.quantity()).orElseThrow(() ->
                    new BusinessConflictException("Không đủ tồn kho cho sản phẩm: " + product.name()));
            stockAfter.put(product.id(), after);
        }

        // Read the current price window only after taking the product locks. A competing buyer
        // may have used the last discount while we were waiting. Conflicts roll back stock too.
        PriceCalculator.Prices current = prices.forOrder(ids);
        List<OrderItem> items = new ArrayList<>();
        for (CreateLine line : lines) {
            Product product = products.get(line.productId());
            FlashSale offer = current.sale(product.id());
            if (offer != null && sales.claimedBy(offer, user.id()) + line.quantity() > limits.flashSaleUnits())
                throw new BusinessConflictException("Mỗi khách chỉ được mua tối đa " + limits.flashSaleUnits()
                        + " suất Flash Sale của " + product.name());
            if (offer != null) offer.requireUnits(line.quantity());
            BigDecimal price = current.unitPrice(product.id(), product.price());
            items.add(new OrderItem(null, product.id(), product.name(), price, line.quantity(),
                    price.multiply(BigDecimal.valueOf(line.quantity()))));
        }
        BigDecimal total = items.stream().map(OrderItem::lineTotal).reduce(BigDecimal.ZERO, BigDecimal::add);
        if (total.compareTo(new BigDecimal("9999999999999.99")) > 0)
            throw new BusinessConflictException("Tổng tiền vượt giới hạn đơn hàng");
        if (expectedTotal != null && expectedTotal.compareTo(total) != 0)
            throw new BusinessConflictException("Giá đã thay đổi. Vui lòng xem lại tổng tiền trước khi đặt hàng.");

        Order saved = orderRepository.save(new Order(null, newOrderCode(), user.id(), recipientName,
                recipientPhone, shippingAddress, OrderStatus.PENDING, null, null, null, items));
        for (CreateLine line : lines) {
            FlashSale offer = current.sale(line.productId());
            if (offer != null) sales.claim(offer, saved.id(), line.quantity());
            int after = stockAfter.get(line.productId());
            inventory.record(line.productId(), saved.id(), "SALE", -line.quantity(), after + line.quantity(),
                    after, saved.orderCode() + "-SALE-" + line.productId(), "Đặt hàng", user.id());
        }
        return saved;
    }

    static User active(Optional<User> found) {
        User user = found.orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy khách hàng"));

        if (user.status() != UserStatus.ACTIVE) {
            throw new BusinessConflictException("Tài khoản khách hàng không ở trạng thái hoạt động");
        }

        return user;
    }

    private String newOrderCode() {
        return "ORD-" + UUID.randomUUID().toString().replace("-", "")
                            .substring(0, 12).toUpperCase(Locale.ROOT);
    }

    public record CreateLine(Long productId, int quantity) {
    }

    /** @param replayed true when the order was created by an earlier request with the same Idempotency-Key */
    public record Placement(Order order, boolean replayed) {}
}
