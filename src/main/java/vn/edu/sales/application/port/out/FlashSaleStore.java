package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.FlashSale;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

public interface FlashSaleStore {
    List<FlashSale> list(Instant now, boolean includeHistory);
    List<FlashSale> current(List<Long> productIds, Instant now, boolean lock);
    boolean overlaps(Long productId, Instant start, Instant end);
    FlashSale insert(Long productId, BigDecimal price, Instant start, Instant end, int quota);
    boolean stop(Long id, Instant now);
    void claim(Long saleId, Long orderId, int quantity);
    void release(Long orderId);
    /** Units of the sale in this customer's orders; cancelled orders have given theirs back. */
    int claimedBy(Long saleId, Long userId);
}
