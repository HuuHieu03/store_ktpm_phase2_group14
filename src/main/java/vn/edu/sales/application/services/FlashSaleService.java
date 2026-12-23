package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.FlashSaleStore;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.TransactionRunner;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;
import vn.edu.sales.domain.model.FlashSale;
import vn.edu.sales.domain.model.ProductStatus;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

public class FlashSaleService {
    private final FlashSaleStore sales;
    private final ProductRepository products;
    private final TransactionRunner transactions;

    public FlashSaleService(FlashSaleStore sales, ProductRepository products, TransactionRunner transactions) {
        this.sales = sales;
        this.products = products;
        this.transactions = transactions;
    }

    public record Schedule(Instant serverTime, List<FlashSale> items) {}

    public Schedule list(boolean includeHistory) {
        Instant now = Instant.now();
        return new Schedule(now, sales.list(now, includeHistory));
    }

    public FlashSale create(Long productId, BigDecimal price, Instant startsAt, Instant endsAt, int quota) {
        Instant start = startsAt.truncatedTo(ChronoUnit.MILLIS);
        Instant end = endsAt.truncatedTo(ChronoUnit.MILLIS);
        return transactions.execute(() -> {
            var product = products.findAllByIdsForUpdate(List.of(productId)).stream()
                    .filter(p -> p.status() == ProductStatus.ACTIVE).findFirst()
                    .orElseThrow(() -> new ResourceNotFoundException("Không tìm thấy sản phẩm đang bán"));
            if (!start.isBefore(end) || !end.isAfter(Instant.now()))
                throw new IllegalArgumentException("Thời gian kết thúc phải sau thời gian bắt đầu và sau hiện tại");
            if (price.signum() <= 0 || price.compareTo(product.price()) >= 0)
                throw new IllegalArgumentException("Giá Flash Sale phải dương và thấp hơn giá bán");
            if (quota < 1 || quota > product.stockQuantity())
                throw new IllegalArgumentException("Số suất Flash Sale phải từ 1 đến số lượng tồn kho");
            if (sales.overlaps(productId, start, end))
                throw new BusinessConflictException("Sản phẩm đã có Flash Sale trong khung giờ này");
            return sales.insert(productId, price, start, end, quota);
        });
    }

    public void stop(Long id) {
        if (!sales.stop(id, Instant.now()))
            throw new BusinessConflictException("Flash Sale không tồn tại hoặc đã kết thúc");
    }

    Map<Long, FlashSale> current(List<Long> productIds, boolean lock) {
        return sales.current(productIds, Instant.now(), lock).stream()
                .collect(Collectors.toMap(FlashSale::productId, Function.identity()));
    }

    int claimedBy(FlashSale sale, Long userId) {
        return sales.claimedBy(sale.id(), userId);
    }

    void claim(FlashSale sale, Long orderId, int quantity) {
        sales.claim(sale.id(), orderId, quantity);
    }
}
