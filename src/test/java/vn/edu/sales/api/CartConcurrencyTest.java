package vn.edu.sales.api;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.services.CartService;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.domain.model.User;
import vn.edu.sales.domain.model.UserStatus;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CyclicBarrier;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Spec L4 AC-1: two PUTs for the same new cart line at the same time both succeed and leave one line.
 * Before the fix, put() counted the line, then inserted; both requests counted 0 and the second insert hit
 * the primary key. H2 only shows the semantics; the contention proof on MySQL is
 * scripts/verify_mysql.py --exercise-cart-put-concurrently.
 */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:l4-cart-concurrency;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE;LOCK_TIMEOUT=15000",
        "spring.jpa.hibernate.ddl-auto=create-drop", "app.seed.enabled=false"
})
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class CartConcurrencyTest {
    private static final String ALICE = "alice-l4@example.test";
    private static final int ROUNDS = 50;

    @Autowired JdbcTemplate jdbc;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired CartService carts;

    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private Long aliceId;
    private Product product;

    @BeforeEach
    void prepare() {
        for (String table : List.of("inventory_movements", "cart_items", "order_items", "orders", "products", "users")) {
            jdbc.update("DELETE FROM " + table);
        }
        aliceId = users.save(new User(null, ALICE, "test-only-hash", "L4", Role.CUSTOMER, UserStatus.ACTIVE, null)).id();
        product = products.save(new Product(null, "L4-KB", "Keyboard", "", new BigDecimal("120000"),
                10, ProductStatus.ACTIVE, null));
    }

    @AfterEach
    void stop() {
        pool.shutdownNow();
    }

    @Test
    @DisplayName("AC-1: two simultaneous PUTs of a new cart line both succeed and leave one line")
    void concurrentPutsOfANewProductBothSucceed() throws Exception {
        List<String> failures = new ArrayList<>();
        for (int round = 0; round < ROUNDS; round++) {
            jdbc.update("DELETE FROM cart_items WHERE user_id = ?", aliceId);
            CyclicBarrier start = new CyclicBarrier(2);
            List<Future<?>> puts = new ArrayList<>();
            for (int quantity : new int[]{1, 2}) {
                puts.add(pool.submit(() -> {
                    start.await(5, TimeUnit.SECONDS);
                    return carts.put(ALICE, product.id(), quantity);
                }));
            }
            for (Future<?> put : puts) {
                try {
                    put.get(30, TimeUnit.SECONDS);
                } catch (Exception failure) {
                    failures.add("round " + round + ": " + failure.getCause());
                }
            }
            List<Integer> quantities = jdbc.queryForList(
                    "SELECT quantity FROM cart_items WHERE user_id = ? AND product_id = ?", Integer.class,
                    aliceId, product.id());
            assertThat(quantities).as("round %d", round).hasSize(1);
            assertThat(quantities.get(0)).as("round %d", round).isIn(1, 2);
        }
        assertThat(failures).isEmpty();
    }
}
