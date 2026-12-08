package vn.edu.sales.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import vn.edu.sales.application.port.out.*;
import vn.edu.sales.application.services.InventoryService;
import vn.edu.sales.application.services.ProductService;
import vn.edu.sales.application.services.AuthService;
import vn.edu.sales.application.services.CurrentUserService;
import vn.edu.sales.application.services.CartService;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.application.services.PasswordChangeService;

@Configuration
public class ApplicationBeanConfig {
    @Bean
    CurrentUserService currentUserService(UserRepository users) {
        return new CurrentUserService(users);
    }

    @Bean
    CartService cartService(CartStore carts, UserRepository users, ProductRepository products,
                            OrderService orders, TransactionRunner transactions) {
        return new CartService(carts, users, products, orders, transactions);
    }

    @Bean
    ProductService productService(ProductRepository products, InventoryStore inventory,
                                  TransactionRunner transactions, UserRepository users) {
        return new ProductService(products, inventory, transactions, users);
    }

    @Bean
    OrderService orderService(OrderRepository orderRepository, ProductRepository productRepository,
                              UserRepository userRepository, TransactionRunner transactionRunner,
                              InventoryStore inventoryStore, OrderSearchStore orderSearchStore) {
        return new OrderService(orderRepository, productRepository, userRepository,
                transactionRunner, inventoryStore, orderSearchStore);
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
