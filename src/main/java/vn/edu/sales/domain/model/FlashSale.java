package vn.edu.sales.domain.model;

import vn.edu.sales.domain.exception.BusinessConflictException;

import java.math.BigDecimal;
import java.time.Instant;

public record FlashSale(Long id, Long productId, String sku, String name, BigDecimal originalPrice,
                        int stockQuantity, BigDecimal salePrice, Instant startsAt, Instant endsAt,
                        int quota, int sold, boolean stopped, boolean productActive) {
    public int remaining() {
        return Math.min(stockQuantity, quota - sold);
    }

    // Checkout has already deducted the requested units from physical stock.
    public BigDecimal priceFor(int quantity) {
        if (quantity > quota - sold)
            throw new BusinessConflictException("Không đủ suất Flash Sale cho " + name
                    + ". Chỉ còn " + (quota - sold) + " suất.");
        return salePrice;
    }
}
