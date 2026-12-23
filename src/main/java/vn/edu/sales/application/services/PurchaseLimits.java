package vn.edu.sales.application.services;

/** What one customer may hold at a time without an admin having confirmed anything. */
public record PurchaseLimits(int cartProducts, int pendingOrders, int flashSaleUnits) {
    public PurchaseLimits {
        if (cartProducts < 1 || pendingOrders < 1 || flashSaleUnits < 1)
            throw new IllegalArgumentException("Purchase limits must be at least 1");
    }
}
