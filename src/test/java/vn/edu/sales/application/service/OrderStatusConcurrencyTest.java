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
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.application.services.OrderStatusService;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.ServiceBusyException;
import vn.edu.sales.domain.model.*;
import vn.edu.sales.infrastructure.persistence.order.StalePendingOrderJob;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.*;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

// L6: customers, admins and the expiry job on several backends act on the same orders at once.
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:l6-order-status;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE;LOCK_TIMEOUT=15000",
        "spring.datasource.hikari.maximum-pool-size=48",
        "spring.jpa.hibernate.ddl-auto=create-drop", "app.seed.enabled=false",
        "app.order.placement-timeout=2s", "app.order.max-pending-per-customer=100",
        // The job bean exists (enabled), but never fires by itself: tests call it.
        "app.order.expiry.enabled=true", "app.order.expiry.pending-ttl=30m", "app.order.expiry.interval=PT24H"
})
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class OrderStatusConcurrencyTest {
    private static final String CUSTOMER = "l6-customer@example.test";
    private static final String ADMIN = "l6-admin@example.test";

    @Autowired OrderService orders;
    @Autowired OrderStatusService orderStatus;
    @Autowired StalePendingOrderJob job;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired JdbcTemplate jdbc;
    @Autowired TransactionTemplate transactions;

    @BeforeEach
    void prepare() {
        for (String table : List.of("order_status_history", "inventory_movements", "cart_items", "order_items",
                "orders", "products", "users")) {
            jdbc.update("DELETE FROM " + table);
        }
        users.save(new User(null, CUSTOMER, "test-only-hash", "L6", Role.CUSTOMER, UserStatus.ACTIVE, null));
        users.save(new User(null, ADMIN, "test-only-hash", "L6", Role.ADMIN, UserStatus.ACTIVE, null));
    }

    private Product product(int stock) {
        return products.save(new Product(null, "L6-" + System.nanoTime(), "L6 product", "",
                new BigDecimal("1000"), stock, ProductStatus.ACTIVE, null));
    }

    private Long placeOrder(Product... items) {
        return orders.create(CUSTOMER, "L6", "0900000000", "L6 address",
                java.util.Arrays.stream(items).map(item -> new OrderService.CreateLine(item.id(), 1)).toList()).id();
    }

    private Long placeStaleOrder(Product... items) {
        Long id = placeOrder(items);
        jdbc.update("UPDATE orders SET created_at=? WHERE id=?", LocalDateTime.now().minusMinutes(31), id);
        return id;
    }

    private Order admin(Long id, OrderStatus next) {
        return orderStatus.changeStatus(ADMIN, id, next, null, null);
    }

    private String status(Long id) {
        return jdbc.queryForObject("SELECT status FROM orders WHERE id=?", String.class, id);
    }

    private int stock(Product product) {
        return jdbc.queryForObject("SELECT stock_quantity FROM products WHERE id=?", Integer.class, product.id());
    }

    private int count(String sql) {
        return jdbc.queryForObject(sql, Integer.class);
    }

    /** Runs every task at once and returns results and exceptions alike. */
    private List<Object> race(List<Callable<?>> tasks) throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(tasks.size());
        CountDownLatch start = new CountDownLatch(1);
        try {
            List<Future<Object>> futures = new ArrayList<>();
            for (Callable<?> task : tasks) {
                futures.add(pool.submit(() -> {
                    start.await();
                    try {
                        return task.call();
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

    /** Runs {@code work} while another transaction keeps the selected row locked for 4 s. */
    private void whileLocked(String selectForUpdate, Long id, Runnable work) throws Exception {
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService holder = Executors.newSingleThreadExecutor();
        try {
            Future<?> lock = holder.submit(() -> transactions.executeWithoutResult(status -> {
                jdbc.queryForList(selectForUpdate, id);
                locked.countDown();
                try {
                    release.await(4, TimeUnit.SECONDS);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                }
            }));
            assertThat(locked.await(10, TimeUnit.SECONDS)).isTrue();
            work.run();
            release.countDown();
            lock.get(30, TimeUnit.SECONDS);
        } finally {
            release.countDown();
            holder.shutdownNow();
        }
    }

    @Test
    void jobCancelsOnlyOldPendingOrdersAndReturnsTheirStock() {
        Product item = product(10);
        Long stale = placeStaleOrder(item);
        Long fresh = placeOrder(item);
        Long confirmed = placeStaleOrder(item);
        admin(confirmed, OrderStatus.CONFIRMED);

        job.cancelStaleOrders();

        assertThat(status(stale)).isEqualTo("CANCELLED");
        assertThat(status(fresh)).isEqualTo("PENDING");
        assertThat(status(confirmed)).isEqualTo("CONFIRMED");
        assertThat(stock(item)).isEqualTo(8);
        assertThat(orderStatus.history(stale)).last().satisfies(change -> {
            assertThat(change.actor()).isEqualTo(OrderActor.SYSTEM);
            assertThat(change.actorUserId()).isNull();
            assertThat(change.reason()).contains("quá hạn");
        });
    }

    @RepeatedTest(3)
    void jobsOnTwoBackendsAndCustomersCancelEachOrderExactlyOnce() throws Exception {
        int count = 24;
        Product first = product(100);
        Product second = product(100);
        List<Long> ids = new ArrayList<>();
        for (int i = 0; i < count; i++) ids.add(i % 2 == 0 ? placeStaleOrder(first, second) : placeStaleOrder(second, first));

        List<Callable<?>> tasks = new ArrayList<>();
        for (int backend = 0; backend < 2; backend++) {
            tasks.add(() -> {
                job.cancelStaleOrders();
                return "job done";
            });
        }
        ids.subList(0, count / 2).forEach(id -> tasks.add(() -> orderStatus.cancelMine(CUSTOMER, id)));
        List<Object> outcomes = race(tasks);

        assertThat(outcomes).noneMatch(Throwable.class::isInstance);
        // An order skipped because a customer held its lock is finished by that customer, so none is left.
        assertThat(count("SELECT COUNT(*) FROM orders WHERE status='CANCELLED'")).isEqualTo(count);
        assertThat(count("SELECT COUNT(*) FROM order_status_history")).isEqualTo(count);
        assertThat(count("SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE_REVERSAL'")).isEqualTo(2 * count);
        assertThat(stock(first)).isEqualTo(100);
        assertThat(stock(second)).isEqualTo(100);
    }

    @Test
    void jobSkipsAnOrderSomeoneIsHandlingInsteadOfWaiting() throws Exception {
        Product item = product(10);
        Long busy = placeStaleOrder(item);
        Long free = placeStaleOrder(item);

        whileLocked("SELECT id FROM orders WHERE id=? FOR UPDATE", busy, () -> {
            long started = System.nanoTime();
            job.cancelStaleOrders();
            assertThat(Duration.ofNanos(System.nanoTime() - started)).isLessThan(Duration.ofMillis(1500));
        });

        assertThat(status(busy)).isEqualTo("PENDING");
        assertThat(status(free)).isEqualTo("CANCELLED");

        job.cancelStaleOrders();
        assertThat(status(busy)).isEqualTo("CANCELLED");
    }

    @Test
    void anOrderThatCannotBeCancelledDoesNotBlockTheOnesAfterIt() {
        Product broken = product(10);
        Product fine = product(10);
        Long stuck = placeStaleOrder(broken);
        Long next = placeStaleOrder(fine);
        jdbc.update("UPDATE products SET stock_quantity=? WHERE id=?", Integer.MAX_VALUE, broken.id());

        job.cancelStaleOrders();

        assertThat(status(stuck)).isEqualTo("PENDING");
        assertThat(status(next)).isEqualTo("CANCELLED");
        assertThat(orderStatus.history(stuck)).hasSize(1);
    }

    @Test
    void cancelStuckBehindAHotProductTimesOutAndCanBeRetried() throws Exception {
        Product hot = product(10);
        Long order = placeOrder(hot);

        whileLocked("SELECT id FROM products WHERE id=? FOR UPDATE", hot.id(), () ->
                assertThatThrownBy(() -> orderStatus.cancelMine(CUSTOMER, order)).isInstanceOf(ServiceBusyException.class));

        // Rolled back completely.
        assertThat(status(order)).isEqualTo("PENDING");
        assertThat(stock(hot)).isEqualTo(9);
        assertThat(count("SELECT COUNT(*) FROM order_status_history")).isZero();

        assertThat(orderStatus.cancelMine(CUSTOMER, order).status()).isEqualTo(OrderStatus.CANCELLED);
        assertThat(stock(hot)).isEqualTo(10);
    }

    @RepeatedTest(5)
    void customerCancelAndAdminConfirmNeverBothWin() throws Exception {
        Product item = product(10);
        Long order = placeOrder(item);

        List<Object> outcomes = race(List.of(
                () -> orderStatus.cancelMine(CUSTOMER, order),
                () -> admin(order, OrderStatus.CONFIRMED)));

        assertThat(outcomes).filteredOn(Order.class::isInstance).hasSize(1);
        assertThat(outcomes).filteredOn(BusinessConflictException.class::isInstance).hasSize(1);
        assertThat(stock(item)).isEqualTo(status(order).equals("CANCELLED") ? 10 : 9);
        assertThat(count("SELECT COUNT(*) FROM order_status_history")).isEqualTo(1);
    }
}
