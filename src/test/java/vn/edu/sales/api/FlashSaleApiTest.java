package vn.edu.sales.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.MeterRegistry;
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
import vn.edu.sales.infrastructure.observability.DataConsistencyJob;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:flash;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "spring.jpa.hibernate.ddl-auto=create-drop", "app.seed.enabled=false",
        "app.order.max-flash-sale-units-per-customer=10", "app.data-check.initial-delay=PT1H"
})
@AutoConfigureMockMvc
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class FlashSaleApiTest {
    private static final String ADMIN = "/api/admin/flash-sales";
    private static final String ADDRESS = """
            "recipientName":"Alice","recipientPhone":"0900000000","shippingAddress":"Ha Noi"
            """;
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @Autowired JdbcTemplate jdbc;
    @Autowired UserRepository users;
    @Autowired ProductRepository products;
    @Autowired TokenProvider tokens;
    @Autowired DataConsistencyJob dataCheck;
    @Autowired MeterRegistry registry;
    private Long product;
    private String alice, bob, admin;
    private final Instant now = Instant.now();

    @BeforeEach
    void prepare() {
        for (String table : List.of("flash_sale_orders", "flash_sales", "order_status_history", "idempotency_keys",
                "inventory_movements", "cart_items", "order_items", "orders", "products", "users"))
            jdbc.update("DELETE FROM " + table);
        alice = user("alice@example.test", Role.CUSTOMER);
        bob = user("bob@example.test", Role.CUSTOMER);
        admin = user("admin@example.test", Role.ADMIN);
        product = products.save(new Product(null, "SALE-1", "Keyboard", "", new BigDecimal("100000"),
                10, ProductStatus.ACTIVE, null)).id();
    }

    private String user(String email, Role role) {
        users.save(new User(null, email, "test-only-hash", "API test", role, UserStatus.ACTIVE, null));
        return "Bearer " + tokens.generate(email, role);
    }

    private MockHttpServletRequestBuilder schedule(int price, int quota, long start, long end) {
        return post(ADMIN).header("Authorization", admin).contentType(MediaType.APPLICATION_JSON).content("""
                {"productId":%d,"salePrice":%d,"quota":%d,"startsAt":"%s","endsAt":"%s"}
                """.formatted(product, price, quota, now.plusSeconds(start), now.plusSeconds(end)));
    }

    private long active(int quota) throws Exception {
        var result = mvc.perform(schedule(75000, quota, -60, 600)).andExpect(status().isCreated()).andReturn();
        return mapper.readTree(result.getResponse().getContentAsByteArray()).get("id").asLong();
    }

    private MockHttpServletRequestBuilder buy(String token, int qty, int expected) {
        return post("/api/orders").header("Authorization", token).contentType(MediaType.APPLICATION_JSON)
                .content("{" + ADDRESS + """
                        ,"items":[{"productId":%d,"quantity":%d}],"expectedTotal":%d}
                        """.formatted(product, qty, expected));
    }

    @Test
    void onlyAdminCanManageAndWindowsCannotOverlap() throws Exception {
        mvc.perform(get(ADMIN)).andExpect(status().isUnauthorized());
        mvc.perform(post(ADMIN).header("Authorization", alice)).andExpect(status().isForbidden());
        mvc.perform(patch(ADMIN + "/1/stop").header("Authorization", bob)).andExpect(status().isForbidden());
        mvc.perform(schedule(100000, 1, -10, 200)).andExpect(status().isBadRequest());
        mvc.perform(schedule(75000, 11, -10, 200)).andExpect(status().isBadRequest());
        mvc.perform(schedule(75000, 1, -20, -10)).andExpect(status().isBadRequest());
        mvc.perform(schedule(75000, 1, 600, 300)).andExpect(status().isBadRequest());
        mvc.perform(schedule(75000, 1, 300, 600)).andExpect(status().isCreated());
        mvc.perform(schedule(80000, 1, 299, 301)).andExpect(status().isConflict());
        mvc.perform(schedule(80000, 1, 600, 900)).andExpect(status().isCreated());
        mvc.perform(get("/api/flash-sales")).andExpect(status().isOk()).andExpect(jsonPath("$.items.length()").value(2));
        mvc.perform(buy(alice, 1, 100000)).andExpect(status().isCreated());
    }

    @Test
    void cartChecksTheQuoteAgainAndKeepsCartOnConflict() throws Exception {
        long id = active(3);
        mvc.perform(put("/api/cart/items/" + product).header("Authorization", alice)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":2}"))
                .andExpect(jsonPath("$[0].unitPrice").value(75000));
        mvc.perform(patch(ADMIN + "/" + id + "/stop").header("Authorization", admin))
                .andExpect(status().isNoContent());
        mvc.perform(get("/api/flash-sales")).andExpect(jsonPath("$.items").isEmpty());
        mvc.perform(post("/api/cart/checkout").header("Authorization", alice).contentType(MediaType.APPLICATION_JSON)
                .content("{" + ADDRESS + ",\"expectedTotal\":150000}")).andExpect(status().isConflict());
        mvc.perform(get("/api/cart").header("Authorization", alice)).andExpect(jsonPath("$[0].unitPrice").value(100000));
        assertThat(products.findById(product).orElseThrow().stockQuantity()).isEqualTo(10);
        active(2);
        mvc.perform(post("/api/cart/checkout").header("Authorization", alice).contentType(MediaType.APPLICATION_JSON)
                .content("{" + ADDRESS + ",\"expectedTotal\":150000}")).andExpect(status().isCreated())
                .andExpect(jsonPath("$.totalAmount").value(150000));
        mvc.perform(get("/api/cart").header("Authorization", alice)).andExpect(jsonPath("$").isEmpty());
    }

    @Test
    void retriesAndCancellationApplyQuotaOnceAndPreserveTheOrderPrice() throws Exception {
        active(2);
        mvc.perform(buy(alice, 3, 225000)).andExpect(status().isConflict());
        mvc.perform(buy(alice, 1, 1)).andExpect(status().isConflict());
        String key = UUID.randomUUID().toString();
        var result = mvc.perform(buy(alice, 2, 150000).header("Idempotency-Key", key))
                .andExpect(status().isCreated()).andExpect(jsonPath("$.items[0].unitPrice").value(75000)).andReturn();
        long order = mapper.readTree(result.getResponse().getContentAsByteArray()).get("id").asLong();
        mvc.perform(buy(alice, 2, 150000).header("Idempotency-Key", key)).andExpect(status().isOk());
        mvc.perform(get("/api/flash-sales")).andExpect(jsonPath("$.items").isEmpty());
        mvc.perform(buy(alice, 1, 75000)).andExpect(status().isConflict());
        assertThat(products.findById(product).orElseThrow().stockQuantity()).isEqualTo(8);
        for (int i = 0; i < 2; i++)
            mvc.perform(patch("/api/orders/" + order + "/cancel").header("Authorization", alice))
                    .andExpect(status().isOk()).andExpect(jsonPath("$.totalAmount").value(150000));
        mvc.perform(get("/api/flash-sales")).andExpect(jsonPath("$.items[0].sold").value(0));
        assertThat(products.findById(product).orElseThrow().stockQuantity()).isEqualTo(10);
    }

    @Test
    void cartAndOrderAgreeOnThePriceOfEveryLine() throws Exception {
        active(3);
        var regular = products.save(new Product(null, "REG-2", "Mouse", "", new BigDecimal("50000"),
                3, ProductStatus.ACTIVE, null));
        for (Long id : List.of(product, regular.id()))
            mvc.perform(put("/api/cart/items/" + id).header("Authorization", alice)
                    .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":2}")).andExpect(status().isOk());
        var cart = mapper.readTree(mvc.perform(get("/api/cart").header("Authorization", alice))
                .andReturn().getResponse().getContentAsByteArray());
        // No expectedTotal, so nothing but the shared price calculation makes the two agree.
        var order = mapper.readTree(mvc.perform(post("/api/cart/checkout").header("Authorization", alice)
                .contentType(MediaType.APPLICATION_JSON).content("{" + ADDRESS + "}"))
                .andExpect(status().isCreated()).andReturn().getResponse().getContentAsByteArray()).get("items");
        java.util.Map<Long, BigDecimal> shown = new java.util.HashMap<>(), charged = new java.util.HashMap<>();
        cart.forEach(l -> shown.put(l.get("productId").asLong(), l.get("unitPrice").decimalValue().stripTrailingZeros()));
        order.forEach(l -> charged.put(l.get("productId").asLong(), l.get("unitPrice").decimalValue().stripTrailingZeros()));
        assertThat(charged).hasSize(2).isEqualTo(shown);
        assertThat(charged.get(product)).isEqualByComparingTo("75000");
    }

    @Test
    void lastPhysicalUnitGetsDiscountAndRegularItemsKeepTheirPrice() throws Exception {
        active(10);
        var regular = products.save(new Product(null, "REG-1", "Mouse", "", new BigDecimal("50000"),
                3, ProductStatus.ACTIVE, null));
        mvc.perform(post("/api/orders").header("Authorization", alice).contentType(MediaType.APPLICATION_JSON)
                .content("{" + ADDRESS + """
                        ,"items":[{"productId":%d,"quantity":10},{"productId":%d,"quantity":2}],"expectedTotal":850000}
                        """.formatted(product, regular.id())))
                .andExpect(status().isCreated()).andExpect(jsonPath("$.totalAmount").value(850000));
        assertThat(products.findById(product).orElseThrow().stockQuantity()).isZero();
        mvc.perform(get(ADMIN).header("Authorization", admin)).andExpect(jsonPath("$.items[0].sold").value(10));
    }

    private List<Integer> mismatches() {
        dataCheck.compare();
        return Stream.of("stock", "total", "restore", "quota").map(check ->
                (int) registry.get("store.data.mismatch").tag("check", check).gauge().value()).toList();
    }

    @Test
    void theDataCheckIsQuietForRealOrdersAndNamesEachKindOfDamage() throws Exception {
        String movement = """
                INSERT INTO inventory_movements(product_id, order_id, movement_type, quantity_change,
                    stock_before, stock_after, created_at) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""";
        jdbc.update(movement, product, null, "OPENING_BALANCE", 10, 0, 10);
        active(5);
        mvc.perform(buy(alice, 2, 150000)).andExpect(status().isCreated());
        var second = mvc.perform(buy(bob, 1, 75000)).andExpect(status().isCreated()).andReturn();
        long order = mapper.readTree(second.getResponse().getContentAsByteArray()).get("id").asLong();
        mvc.perform(patch("/api/orders/" + order + "/cancel").header("Authorization", bob)).andExpect(status().isOk());
        assertThat(mismatches()).containsExactly(0, 0, 0, 0);

        jdbc.update("UPDATE products SET stock_quantity = stock_quantity + 1");
        assertThat(mismatches()).containsExactly(1, 0, 0, 0);
        // The same unit with a movement: the cancelled order gave its unit back twice, which "stock" cannot see.
        jdbc.update(movement, product, order, "SALE_REVERSAL", 1, 8, 9);
        assertThat(mismatches()).containsExactly(0, 0, 1, 0);
        jdbc.update("UPDATE orders SET total_amount = total_amount + 1 WHERE id = ?", order);
        jdbc.update("UPDATE flash_sales SET sold = sold + 1");
        assertThat(mismatches()).containsExactly(0, 1, 1, 1);
    }

    @Test
    void twoBuyersCannotBothGetTheLastDiscount() throws Exception {
        active(1);
        var gate = new CyclicBarrier(2);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var attempts = List.of(alice, bob).stream().map(token -> pool.submit(() -> {
                gate.await(5, TimeUnit.SECONDS);
                return mvc.perform(buy(token, 1, 75000)).andReturn().getResponse().getStatus();
            })).toList();
            assertThat(List.of(attempts.getFirst().get(), attempts.getLast().get())).containsExactlyInAnyOrder(201, 409);
        }
        assertThat(products.findById(product).orElseThrow().stockQuantity()).isEqualTo(9);
        mvc.perform(get(ADMIN).header("Authorization", admin)).andExpect(jsonPath("$.items[0].sold").value(1));
    }
}
