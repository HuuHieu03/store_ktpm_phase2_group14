package vn.edu.sales.application.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.RepeatedTest;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import org.springframework.transaction.support.TransactionTemplate;
import vn.edu.sales.application.port.out.CartStore;
import vn.edu.sales.application.port.out.IdempotencyStore;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.services.CartService;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.domain.exception.RequestInProgressException;
import vn.edu.sales.domain.exception.ServiceBusyException;
import vn.edu.sales.domain.model.*;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.*;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

// CONC-03 / L5: many copies of one request (double click, client retries, two backends) race each other.
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:conc03-idempotency;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE;LOCK_TIMEOUT=10000",
        "spring.datasource.hikari.maximum-pool-size=32",
        "spring.jpa.hibernate.ddl-auto=create-drop", "app.seed.enabled=false",
        "app.order.placement-timeout=1s"
})
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class OrderIdempotencyConcurrencyTest {
    private static final String EMAIL = "idem-race@example.test";

    @Autowired OrderService orders;
    @Autowired CartService carts;
    @Autowired CartStore cartStore;
    @Autowired IdempotencyStore keys;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired JdbcTemplate jdbc;
    @Autowired TransactionTemplate transactions;
    private Long userId;

    @BeforeEach
    void prepare() {
        for (String table : List.of("idempotency_keys", "inventory_movements", "cart_items", "order_items",
                "orders", "products", "users")) {
            jdbc.update("DELETE FROM " + table);
        }
        userId = users.save(new User(null, EMAIL, "test-only-hash", "Race", Role.CUSTOMER,
                UserStatus.ACTIVE, null)).id();
    }

    private Product product(int stock) {
        return products.save(new Product(null, "IDEM-RACE-" + System.nanoTime(), "Race product", "",
                new BigDecimal("1000"), stock, ProductStatus.ACTIVE, null));
    }

    private OrderService.Placement place(String key, Long productId) {
        return orders.place(EMAIL, key, "Race", "0900000000", "Race address",
                List.of(new OrderService.CreateLine(productId, 1)));
    }

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    private <T> List<Object> race(int copies, Supplier<T> request) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(copies);
        CountDownLatch start = new CountDownLatch(1);
        try {
            List<Future<Object>> futures = new ArrayList<>();
            for (int i = 0; i < copies; i++) {
                futures.add(pool.submit(() -> {
                    start.await();
                    try {
                        return request.get();
                    } catch (RuntimeException failure) {
                        return failure;
                    }
                }));
            }
            start.countDown();
            List<Object> outcomes = new ArrayList<>();
            for (Future<Object> future : futures) outcomes.add(future.get(60, TimeUnit.SECONDS));
            return outcomes;
        } finally {
            pool.shutdownNow();
        }
    }

    /** Exactly one copy creates the order; every other copy replays it or is told to retry. */
    private void assertOneOrder(List<Object> outcomes, Long productId, int initialStock) {
        List<OrderService.Placement> created = outcomes.stream().filter(OrderService.Placement.class::isInstance)
                .map(OrderService.Placement.class::cast).filter(placement -> !placement.replayed()).toList();
        assertThat(created).hasSize(1);
        Long orderId = created.get(0).order().id();
        for (Object outcome : outcomes) {
            if (outcome instanceof OrderService.Placement placement) {
                assertThat(placement.order().id()).isEqualTo(orderId);
            } else {
                // The only acceptable failure: "same key is still being processed, retry" (409 + Retry-After).
                assertThat(outcome).isInstanceOf(RequestInProgressException.class);
            }
        }
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(1);
        assertThat(count("SELECT stock_quantity FROM products WHERE id=?", productId)).isEqualTo(initialStock - 1);
        assertThat(count("SELECT COUNT(*) FROM inventory_movements WHERE product_id=? AND movement_type='SALE'",
                productId)).isEqualTo(1);
        assertThat(count("SELECT COUNT(*) FROM idempotency_keys WHERE order_id=?", orderId)).isEqualTo(1);
    }

    @RepeatedTest(3)
    void twentyCopiesOfOneOrderCreateExactlyOneOrder() throws Exception {
        Product hot = product(100);

        List<Object> outcomes = race(20, () -> place("double-click", hot.id()));

        assertOneOrder(outcomes, hot.id(), 100);
    }

    @RepeatedTest(3)
    void concurrentCheckoutsWithOneKeyCreateExactlyOneOrder() throws Exception {
        Product item = product(100);
        cartStore.put(userId, item.id(), 1);

        List<Object> outcomes = race(5, () -> carts.checkout(EMAIL, "checkout-twice", "Race", "0900000000",
                "Race address"));

        assertOneOrder(outcomes, item.id(), 100);
        assertThat(cartStore.findByUser(userId)).isEmpty();
    }

    @Test
    void differentKeysAreIndependentOrders() throws Exception {
        Product hot = product(100);

        List<Object> outcomes = new ArrayList<>();
        for (int i = 0; i < 4; i++) {
            String key = "key-" + i;
            outcomes.addAll(race(3, () -> place(key, hot.id())));
        }

        assertThat(outcomes).allSatisfy(outcome -> assertThat(outcome)
                .isInstanceOfAny(OrderService.Placement.class, RequestInProgressException.class));
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(4);
        assertThat(count("SELECT stock_quantity FROM products WHERE id=?", hot.id())).isEqualTo(96);
    }

    @Test
    void orderStuckBehindARowLockTimesOutWith503AndCanBeRetried() throws Exception {
        Product hot = product(10);
        CountDownLatch locked = new CountDownLatch(1);
        ExecutorService holder = Executors.newSingleThreadExecutor();
        try {
            // Another transaction keeps the product row locked longer than the 1 s placement timeout.
            Future<?> lock = holder.submit(() -> transactions.executeWithoutResult(status -> {
                jdbc.queryForObject("SELECT stock_quantity FROM products WHERE id=? FOR UPDATE", Integer.class,
                        hot.id());
                locked.countDown();
                sleep(Duration.ofMillis(2500));
            }));
            assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();

            assertThatThrownBy(() -> place("slow-key", hot.id())).isInstanceOf(ServiceBusyException.class);
            lock.get(30, TimeUnit.SECONDS);
        } finally {
            holder.shutdownNow();
        }

        // Rolled back completely: no order, no stock change, and no key left behind to block the retry.
        assertThat(count("SELECT COUNT(*) FROM orders")).isZero();
        assertThat(count("SELECT stock_quantity FROM products WHERE id=?", hot.id())).isEqualTo(10);
        assertThat(count("SELECT COUNT(*) FROM idempotency_keys")).isZero();

        OrderService.Placement retry = place("slow-key", hot.id());
        assertThat(retry.replayed()).isFalse();
        assertThat(count("SELECT stock_quantity FROM products WHERE id=?", hot.id())).isEqualTo(9);
    }

    @Test
    void cleanupDeletesOnlyExpiredKeys() {
        jdbc.update("INSERT INTO idempotency_keys(user_id, idem_key, request_hash, created_at) "
                + "VALUES (?, 'old', ?, TIMESTAMPADD(HOUR, -25, CURRENT_TIMESTAMP))", userId, "a".repeat(64));
        jdbc.update("INSERT INTO idempotency_keys(user_id, idem_key, request_hash) VALUES (?, 'fresh', ?)",
                userId, "b".repeat(64));

        assertThat(keys.deleteOlderThan(Duration.ofHours(24))).isEqualTo(1);
        assertThat(jdbc.queryForList("SELECT idem_key FROM idempotency_keys", String.class)).containsExactly("fresh");
    }

    private static void sleep(Duration duration) {
        try {
            Thread.sleep(duration.toMillis());
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
    }
}
