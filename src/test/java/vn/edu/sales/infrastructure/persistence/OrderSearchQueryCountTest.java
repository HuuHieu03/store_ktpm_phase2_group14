package vn.edu.sales.infrastructure.persistence;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.BeansException;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.config.BeanPostProcessor;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.services.OrderQueryService;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.domain.model.*;

import javax.sql.DataSource;
import java.lang.reflect.Proxy;
import java.math.BigDecimal;
import java.sql.Connection;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:l7-query-count;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "spring.jpa.hibernate.ddl-auto=create-drop",
        "app.seed.enabled=false", "app.order.max-pending-per-customer=100"
})
@Import(OrderSearchQueryCountTest.QueryCounterConfig.class)
class OrderSearchQueryCountTest {
    @Autowired OrderService orderService;
    @Autowired OrderQueryService orderQueries;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired JdbcTemplate jdbc;
    @Autowired AtomicInteger sqlCounter;

    private String aliceEmail;

    @BeforeEach
    void setUp() {
        for (String table : List.of("order_status_history", "idempotency_keys", "inventory_movements", "cart_items", "order_items", "orders", "products", "users")) {
            jdbc.update("DELETE FROM " + table);
        }
        aliceEmail = "alice-l7@example.test";
        users.save(new User(null, aliceEmail, "hash", "Alice L7", Role.CUSTOMER, UserStatus.ACTIVE, null));
        Product p1 = products.save(new Product(null, "L7-P1", "Product 1", "", new BigDecimal("10000"), 1000, ProductStatus.ACTIVE, null));
        Product p2 = products.save(new Product(null, "L7-P2", "Product 2", "", new BigDecimal("20000"), 1000, ProductStatus.ACTIVE, null));

        for (int i = 0; i < 25; i++) {
            orderService.create(aliceEmail, "Alice", "0900000000", "Ha Noi", List.of(
                    new OrderService.CreateLine(p1.id(), 1),
                    new OrderService.CreateLine(p2.id(), 2)
            ));
        }
    }

    @Test
    void searchAllFetchesFullPageWithItemsInAtMostThreeQueries() {
        sqlCounter.set(0);

        OrderQueryService.OrderPage page = orderQueries.searchAll(null, "", 0, 20);
        int queries = sqlCounter.get();

        assertThat(page.items()).hasSize(20);
        assertThat(page.totalElements()).isEqualTo(25);
        assertThat(page.totalPages()).isEqualTo(2);
        assertThat(page.items()).allSatisfy(order -> assertThat(order.items()).hasSize(2));
        assertThat(page.items()).extracting(Order::id).isSortedAccordingTo((a, b) -> Long.compare(b, a));
        assertThat(queries).isLessThanOrEqualTo(3);
    }

    @Test
    void searchMineFetchesFullPageWithItemsWithoutNPlusOne() {
        sqlCounter.set(0);

        OrderQueryService.OrderPage page = orderQueries.searchMine(aliceEmail, OrderStatus.PENDING, "", 0, 20);
        int queries = sqlCounter.get();

        assertThat(page.items()).hasSize(20);
        assertThat(page.items()).allSatisfy(order -> assertThat(order.items()).hasSize(2));
        // 1 query for activeUser(email) + <= 3 queries for search (COUNT, SELECT ids, batch fetch)
        assertThat(queries).isLessThanOrEqualTo(4);
    }

    @Test
    void searchEmptyPageDoesNotTriggerBatchFetch() {
        sqlCounter.set(0);

        OrderQueryService.OrderPage page = orderQueries.searchAll(OrderStatus.COMPLETED, "NO_MATCH", 0, 20);
        int queries = sqlCounter.get();

        assertThat(page.items()).isEmpty();
        assertThat(page.totalElements()).isZero();
        assertThat(queries).isLessThanOrEqualTo(2);
    }

    @TestConfiguration
    static class QueryCounterConfig {
        @Bean
        AtomicInteger sqlCounter() {
            return new AtomicInteger();
        }

        @Bean
        BeanPostProcessor dataSourceCountingProxy(AtomicInteger sqlCounter) {
            return new BeanPostProcessor() {
                @Override
                public Object postProcessAfterInitialization(Object bean, String beanName) throws BeansException {
                    if (bean instanceof DataSource ds) {
                        return Proxy.newProxyInstance(
                                DataSource.class.getClassLoader(),
                                new Class<?>[]{DataSource.class},
                                (proxy, method, args) -> {
                                    Object result = method.invoke(ds, args);
                                    if ("getConnection".equals(method.getName()) && result instanceof Connection conn) {
                                        return Proxy.newProxyInstance(
                                                Connection.class.getClassLoader(),
                                                new Class<?>[]{Connection.class},
                                                (cProxy, cMethod, cArgs) -> {
                                                    String name = cMethod.getName();
                                                    if ("prepareStatement".equals(name) || "createStatement".equals(name) || "prepareCall".equals(name)) {
                                                        sqlCounter.incrementAndGet();
                                                    }
                                                    return cMethod.invoke(conn, cArgs);
                                                }
                                        );
                                    }
                                    return result;
                                }
                        );
                    }
                    return bean;
                }
            };
        }
    }
}
