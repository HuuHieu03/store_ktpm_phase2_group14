package vn.edu.sales.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import vn.edu.sales.application.port.out.*;
import vn.edu.sales.domain.model.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.*;
import java.util.function.IntFunction;
import java.util.stream.IntStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/** One customer must not be able to hold all the stock or all the discounts, not even with simultaneous requests. */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:limits;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "spring.jpa.hibernate.ddl-auto=create-drop", "app.seed.enabled=false",
        "app.cart.max-products=2", "app.order.max-pending-per-customer=3",
        "app.order.max-flash-sale-units-per-customer=2"
})
@AutoConfigureMockMvc
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class PurchaseLimitsApiTest {
    private static final int PARALLEL = 8;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @Autowired JdbcTemplate jdbc;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired FlashSaleStore sales;
    @Autowired TokenProvider tokens;
    private String alice, bob;

    @BeforeEach
    void prepare() {
        for (String table : List.of("flash_sale_orders", "flash_sales", "order_status_history", "idempotency_keys",
                "inventory_movements", "cart_items", "order_items", "orders", "products", "users"))
            jdbc.update("DELETE FROM " + table);
        alice = customer("alice@example.test");
        bob = customer("bob@example.test");
    }

    private String customer(String email) {
        users.save(new User(null, email, "test-only-hash", "API test", Role.CUSTOMER, UserStatus.ACTIVE, null));
        return "Bearer " + tokens.generate(email, Role.CUSTOMER);
    }

    private long product(String sku, int stock) {
        return products.save(new Product(null, sku, sku, "", new BigDecimal("100000"), stock,
                ProductStatus.ACTIVE, null)).id();
    }

    private int stock(long product) {
        return products.findById(product).orElseThrow().stockQuantity();
    }

    private MockHttpServletRequestBuilder buy(String token, long product, int quantity) {
        return post("/api/orders").header("Authorization", token).contentType(MediaType.APPLICATION_JSON).content("""
                {"recipientName":"A","recipientPhone":"0900000000","shippingAddress":"Ha Noi",
                 "items":[{"productId":%d,"quantity":%d}]}""".formatted(product, quantity));
    }

    private MockHttpServletRequestBuilder addToCart(String token, long product) {
        return put("/api/cart/items/" + product).header("Authorization", token)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":1}");
    }

    private long succeeded(int expected, IntFunction<MockHttpServletRequestBuilder> request) throws Exception {
        var gate = new CyclicBarrier(PARALLEL);
        try (var pool = Executors.newFixedThreadPool(PARALLEL)) {
            var replies = IntStream.range(0, PARALLEL).mapToObj(i -> pool.submit(() -> {
                gate.await(5, TimeUnit.SECONDS);
                return mvc.perform(request.apply(i)).andReturn().getResponse().getStatus();
            })).toList();
            long ok = 0;
            for (var reply : replies) {
                assertThat(reply.get()).isIn(expected, 409);
                if (reply.get() == expected) ok++;
            }
            return ok;
        }
    }

    @Test
    void simultaneousOrdersStopAtThePendingLimitAndCancellingMakesRoom() throws Exception {
        long item = product("P1", 100);

        assertThat(succeeded(201, i -> buy(alice, item, 1))).isEqualTo(3);
        assertThat(stock(item)).isEqualTo(97);
        mvc.perform(buy(alice, item, 1)).andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("BUSINESS_CONFLICT"));
        mvc.perform(buy(bob, item, 1)).andExpect(status().isCreated());

        Long order = jdbc.queryForObject("SELECT MIN(o.id) FROM orders o JOIN users u ON u.id=o.user_id "
                + "WHERE u.email='alice@example.test'", Long.class);
        mvc.perform(patch("/api/orders/" + order + "/cancel").header("Authorization", alice)).andExpect(status().isOk());
        mvc.perform(buy(alice, item, 1)).andExpect(status().isCreated());
    }

    @Test
    void retryOfAnOrderAlreadyPlacedIsAnsweredEvenAtTheLimit() throws Exception {
        long item = product("P1", 100);
        for (int i = 0; i < 3; i++)
            mvc.perform(buy(alice, item, 1).header("Idempotency-Key", "retry-key-" + i)).andExpect(status().isCreated());
        mvc.perform(buy(alice, item, 1).header("Idempotency-Key", "retry-key-2")).andExpect(status().isOk());
        assertThat(stock(item)).isEqualTo(97);
    }

    @Test
    void checkoutAtTheLimitKeepsCartAndStock() throws Exception {
        long item = product("P1", 100);
        for (int i = 0; i < 3; i++) mvc.perform(buy(alice, item, 1)).andExpect(status().isCreated());
        mvc.perform(addToCart(alice, item)).andExpect(status().isOk());
        mvc.perform(post("/api/cart/checkout").header("Authorization", alice).contentType(MediaType.APPLICATION_JSON)
                .content("{\"recipientName\":\"A\",\"recipientPhone\":\"0900000000\",\"shippingAddress\":\"Ha Noi\"}"))
                .andExpect(status().isConflict());
        mvc.perform(get("/api/cart").header("Authorization", alice)).andExpect(jsonPath("$.length()").value(1));
        assertThat(stock(item)).isEqualTo(97);
    }

    @Test
    void simultaneousAddsStopAtTheCartLimitButQuantitiesCanStillChange() throws Exception {
        long[] items = IntStream.range(0, PARALLEL).mapToLong(i -> product("C" + i, 5)).toArray();

        assertThat(succeeded(200, i -> addToCart(alice, items[i]))).isEqualTo(2);
        Long inCart = jdbc.queryForObject("SELECT MIN(product_id) FROM cart_items", Long.class);
        mvc.perform(put("/api/cart/items/" + inCart).header("Authorization", alice)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":3}")).andExpect(status().isOk());
    }

    @Test
    void oneCustomerCannotTakeEveryDiscount() throws Exception {
        long item = product("F1", 100);
        Instant now = Instant.now();
        sales.insert(item, new BigDecimal("75000"), now.minusSeconds(60), now.plusSeconds(600), 10);

        mvc.perform(buy(alice, item, 3)).andExpect(status().isConflict());
        assertThat(succeeded(201, i -> buy(alice, item, 1))).isEqualTo(2);
        mvc.perform(buy(bob, item, 2)).andExpect(status().isCreated());
        assertThat(jdbc.queryForObject("SELECT sold FROM flash_sales", Integer.class)).isEqualTo(4);
        assertThat(stock(item)).isEqualTo(96);

        Long order = jdbc.queryForObject("SELECT MIN(o.id) FROM orders o JOIN users u ON u.id=o.user_id "
                + "WHERE u.email='alice@example.test'", Long.class);
        mvc.perform(patch("/api/orders/" + order + "/cancel").header("Authorization", alice)).andExpect(status().isOk());
        mvc.perform(buy(alice, item, 1)).andExpect(status().isCreated());
    }
}
