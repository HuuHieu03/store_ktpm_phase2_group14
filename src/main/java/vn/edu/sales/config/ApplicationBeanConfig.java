package vn.edu.sales.config;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import vn.edu.sales.application.port.out.*;
import vn.edu.sales.application.services.FlashSaleService;
import vn.edu.sales.application.services.InventoryService;
import vn.edu.sales.application.services.ProductService;
import vn.edu.sales.application.services.AuthService;
import vn.edu.sales.application.services.CurrentUserService;
import vn.edu.sales.application.services.CartService;
import vn.edu.sales.application.services.OrderQueryService;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.application.services.OrderStatusService;
import vn.edu.sales.application.services.PasswordChangeService;
import vn.edu.sales.application.services.PriceCalculator;
import vn.edu.sales.application.services.PurchaseLimits;

import java.time.Duration;

@Configuration
@EnableScheduling
public class ApplicationBeanConfig {
    @Bean
    CurrentUserService currentUserService(UserRepository users) {
        return new CurrentUserService(users);
    }

    @Bean
    FlashSaleService flashSaleService(FlashSaleStore sales, ProductRepository products, TransactionRunner transactions) {
        return new FlashSaleService(sales, products, transactions);
    }

    @Bean
    PriceCalculator priceCalculator(FlashSaleService sales) {
        return new PriceCalculator(sales);
    }

    @Bean
    PurchaseLimits purchaseLimits(@Value("${app.cart.max-products:50}") int cartProducts,
                                  @Value("${app.order.max-pending-per-customer:10}") int pendingOrders,
                                  @Value("${app.order.max-flash-sale-units-per-customer:5}") int flashSaleUnits) {
        return new PurchaseLimits(cartProducts, pendingOrders, flashSaleUnits);
    }

    @Bean
    CartService cartService(CartStore carts, UserRepository users, ProductRepository products,
                            OrderService orders, TransactionRunner transactions, PriceCalculator prices,
                            PurchaseLimits limits) {
        return new CartService(carts, users, products, orders, transactions, prices, limits);
    }

    @Bean
    ProductService productService(ProductRepository products, ObjectProvider<ProductCatalog> catalog,
                                  InventoryStore inventory, TransactionRunner transactions, UserRepository users) {
        // A replica-aware catalog exists only with app.read-replica.enabled=true; otherwise read the primary.
        return new ProductService(products, catalog.getIfAvailable(() -> ProductCatalog.from(products)),
                inventory, transactions, users);
    }

    @Bean
    OrderService orderService(OrderRepository orderRepository, ProductRepository productRepository,
                              UserRepository userRepository, TransactionRunner transactionRunner,
                              InventoryStore inventoryStore, IdempotencyStore idempotencyStore,
                              FlashSaleService sales, PriceCalculator prices,
                              @Value("${app.order.placement-timeout:5s}") Duration placementTimeout,
                              PurchaseLimits limits) {
        return new OrderService(orderRepository, productRepository, userRepository,
                transactionRunner, inventoryStore, idempotencyStore, sales, prices, placementTimeout, limits);
    }

    @Bean
    OrderQueryService orderQueryService(OrderRepository orders, UserRepository users, OrderSearchStore searches) {
        return new OrderQueryService(orders, users, searches);
    }

    @Bean
    OrderStatusService orderStatusService(OrderRepository orderRepository, ProductRepository productRepository,
                                          UserRepository userRepository, TransactionRunner transactionRunner,
                                          InventoryStore inventoryStore, OrderStatusHistoryStore historyStore, FlashSaleStore sales,
                                          @Value("${app.order.placement-timeout:5s}") Duration timeout) {
        return new OrderStatusService(orderRepository, productRepository, userRepository,
                transactionRunner, inventoryStore, historyStore, sales, timeout);
    }

    @Bean
    AuthService authService(UserRepository users, PasswordHasher passwords,
                            TokenProvider tokens, TokenRevocationPort tokenRevocation) {
        return new AuthService(users, passwords, tokens, tokenRevocation);
    }

    @Bean
    InventoryService inventoryService(InventoryStore inventory, ProductRepository products,
                                      UserRepository users, TransactionRunner transactions) {
        return new InventoryService(inventory, products, users, transactions);
    }

    @Bean
    PasswordChangeService passwordChangeService(UserRepository users, PasswordHasher passwords,
                                                TransactionRunner transactions,
                                                TokenRevocationPort tokenRevocation) {
        return new PasswordChangeService(users, passwords, transactions, tokenRevocation);
    }
}
