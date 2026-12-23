package vn.edu.sales.application.services;

import vn.edu.sales.domain.model.FlashSale;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/**
 * The only place that decides what a customer pays for a product, so the cart and the order cannot disagree.
 * A new kind of discount is added here.
 */
public class PriceCalculator {
    private final FlashSaleService sales;

    public PriceCalculator(FlashSaleService sales) {
        this.sales = sales;
    }

    /** Prices to show. Takes no lock, so placing the order may still find that the last unit was sold. */
    Prices forCart(List<Long> productIds) {
        return new Prices(sales.current(productIds, false).entrySet().stream()
                .filter(sale -> sale.getValue().remaining() != 0)
                .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue)));
    }

    /**
     * Prices to charge. Call inside the order transaction, after the product rows are locked: a competing buyer may
     * have taken the last discounted unit while this one was waiting. Also locks the sales until the end.
     */
    Prices forOrder(List<Long> productIds) {
        return new Prices(sales.current(productIds, true));
    }

    record Prices(Map<Long, FlashSale> sales) {
        /** The sale that sets this product's price, or null when it sells at the list price. */
        FlashSale sale(Long productId) {
            return sales.get(productId);
        }

        BigDecimal unitPrice(Long productId, BigDecimal listPrice) {
            FlashSale sale = sale(productId);
            return sale == null ? listPrice : sale.salePrice();
        }
    }
}
