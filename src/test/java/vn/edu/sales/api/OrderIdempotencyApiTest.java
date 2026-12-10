package vn.edu.sales.api;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.support.MemberAApiTestSupport;

import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// CONC-03 / L5: a retry with the same Idempotency-Key must not create a second order or decrease stock twice.
class OrderIdempotencyApiTest extends MemberAApiTestSupport {
    private static final String KEY = "Idempotency-Key";
    private String admin;
    private String customer;
    private long productId;

    @BeforeEach
    void prepare() throws Exception {
        createUser("idem-admin@example.test", Role.ADMIN);
        admin = login("idem-admin@example.test", ORIGINAL);
        customer = registerCustomer();
        productId = product("IDEM-1", 10);
    }

    private long product(String sku, int stock) throws Exception {
        var result = mvc.perform(post("/api/products").header("Authorization", "Bearer " + admin)
                .contentType(MediaType.APPLICATION_JSON).content("""
                {"sku":"%s","name":"Idempotency product","price":100.00,"stockQuantity":%d}
                """.formatted(sku, stock))).andExpect(status().isCreated()).andReturn();
        return payload(result).path("id").asLong();
    }

    private String order(long product, int quantity) {
        return """
                {"recipientName":"Receiver","recipientPhone":"0900000000","shippingAddress":"Test address",
                 "items":[{"productId":%d,"quantity":%d}]}
                """.formatted(product, quantity);
    }

    private MvcResult placeOrder(String token, String key, String body) throws Exception {
        var request = post("/api/orders").header("Authorization", "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON).content(body);
        if (key != null) request.header(KEY, key);
        return mvc.perform(request).andReturn();
    }

    private MvcResult checkout(String key, String recipientName) throws Exception {
        return mvc.perform(post("/api/cart/checkout").header("Authorization", "Bearer " + customer)
                .header(KEY, key).contentType(MediaType.APPLICATION_JSON).content("""
                {"recipientName":"%s","recipientPhone":"0900000000","shippingAddress":"Test address"}
                """.formatted(recipientName))).andReturn();
    }

    private int count(String sql, Object... args) {
        return jdbc.queryForObject(sql, Integer.class, args);
    }

    private int stock(long product) {
        return count("SELECT stock_quantity FROM products WHERE id=?", product);
    }

    private int sales(long product) {
        return count("SELECT COUNT(*) FROM inventory_movements WHERE product_id=? AND movement_type='SALE'", product);
    }

    @Test
    void withoutHeaderEveryPostIsANewOrderAsBefore() throws Exception {
        assertThat(placeOrder(customer, null, order(productId, 1)).getResponse().getStatus()).isEqualTo(201);
        assertThat(placeOrder(customer, null, order(productId, 1)).getResponse().getStatus()).isEqualTo(201);

        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(2);
        assertThat(stock(productId)).isEqualTo(8);
        assertThat(count("SELECT COUNT(*) FROM idempotency_keys")).isZero();
    }

    @Test
    void retryWithSameKeyReturnsTheFirstOrderAndDecreasesStockOnce() throws Exception {
        String key = UUID.randomUUID().toString();

        MvcResult first = placeOrder(customer, key, order(productId, 3));
        MvcResult retry = placeOrder(customer, key, order(productId, 3));

        assertThat(first.getResponse().getStatus()).isEqualTo(201);
        assertThat(first.getResponse().getHeader("Idempotent-Replayed")).isNull();
        assertThat(retry.getResponse().getStatus()).isEqualTo(200);
        assertThat(retry.getResponse().getHeader("Idempotent-Replayed")).isEqualTo("true");
        assertThat(payload(retry).path("id")).isEqualTo(payload(first).path("id"));
        assertThat(payload(retry).path("orderCode")).isEqualTo(payload(first).path("orderCode"));
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(1);
        assertThat(stock(productId)).isEqualTo(7);
        assertThat(sales(productId)).isEqualTo(1);
        assertThat(count("SELECT COUNT(*) FROM idempotency_keys WHERE order_id=?",
                payload(first).path("id").asLong())).isEqualTo(1);
    }

    @Test
    void sameKeyWithDifferentBodyIsRejectedWith422() throws Exception {
        String key = UUID.randomUUID().toString();
        assertThat(placeOrder(customer, key, order(productId, 1)).getResponse().getStatus()).isEqualTo(201);

        MvcResult reused = placeOrder(customer, key, order(productId, 2));

        assertError(reused, 422, "IDEMPOTENCY_KEY_REUSED", "/api/orders");
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(1);
        assertThat(stock(productId)).isEqualTo(9);
    }

    @Test
    void failedAttemptIsNotRememberedSoTheSameKeyCanSucceedLater() throws Exception {
        String key = UUID.randomUUID().toString();
        long scarce = product("IDEM-SCARCE", 1);

        MvcResult outOfStock = placeOrder(customer, key, order(scarce, 2));
        assertError(outOfStock, 409, "BUSINESS_CONFLICT", "/api/orders");
        assertThat(count("SELECT COUNT(*) FROM idempotency_keys")).isZero();

        mvc.perform(post("/api/admin/products/{id}/inventory/adjustments", scarce).header("Authorization", "Bearer " + admin)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantityChange\":4,\"note\":\"Restock\"}"))
                .andExpect(status().isCreated());
        MvcResult retry = placeOrder(customer, key, order(scarce, 2));

        assertThat(retry.getResponse().getStatus()).isEqualTo(201);
        assertThat(stock(scarce)).isEqualTo(3);
    }

    @Test
    void keysBelongToOneCustomerSoTwoCustomersMayUseTheSameValue() throws Exception {
        createUser("idem-other@example.test", Role.CUSTOMER);
        String other = login("idem-other@example.test", ORIGINAL);

        assertThat(placeOrder(customer, "shared-key", order(productId, 1)).getResponse().getStatus()).isEqualTo(201);
        assertThat(placeOrder(other, "shared-key", order(productId, 1)).getResponse().getStatus()).isEqualTo(201);

        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(2);
        assertThat(stock(productId)).isEqualTo(8);
    }

    @Test
    void keysAreCaseSensitive() throws Exception {
        assertThat(placeOrder(customer, "Key-A", order(productId, 1)).getResponse().getStatus()).isEqualTo(201);
        assertThat(placeOrder(customer, "key-a", order(productId, 1)).getResponse().getStatus()).isEqualTo(201);

        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(2);
    }

    @Test
    void malformedKeyIs400AndNothingIsWritten() throws Exception {
        for (String key : new String[]{"x".repeat(65), "has space", "khóa", ""}) {
            assertError(placeOrder(customer, key, order(productId, 1)), 400, "INVALID_REQUEST", "/api/orders");
        }
        assertThat(count("SELECT COUNT(*) FROM orders")).isZero();
        assertThat(stock(productId)).isEqualTo(10);
    }

    @Test
    void checkoutRetryReturnsTheOrderInsteadOfEmptyCart() throws Exception {
        String key = UUID.randomUUID().toString();
        mvc.perform(put("/api/cart/items/{id}", productId).header("Authorization", "Bearer " + customer)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":2}")).andExpect(status().isOk());

        MvcResult first = checkout(key, "Receiver");
        MvcResult retry = checkout(key, "Receiver");

        assertThat(first.getResponse().getStatus()).isEqualTo(201);
        assertThat(retry.getResponse().getStatus()).isEqualTo(200);
        assertThat(retry.getResponse().getHeader("Idempotent-Replayed")).isEqualTo("true");
        assertThat(payload(retry).path("id")).isEqualTo(payload(first).path("id"));
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(1);
        assertThat(count("SELECT COUNT(*) FROM cart_items")).isZero();
        assertThat(stock(productId)).isEqualTo(8);

        // The same key on checkout with another recipient is a different request.
        assertError(checkout(key, "Someone else"), 422, "IDEMPOTENCY_KEY_REUSED", "/api/cart/checkout");
    }

    @Test
    void keyUsedForCheckoutCannotBeReusedForDirectOrder() throws Exception {
        String key = UUID.randomUUID().toString();
        mvc.perform(put("/api/cart/items/{id}", productId).header("Authorization", "Bearer " + customer)
                .contentType(MediaType.APPLICATION_JSON).content("{\"quantity\":1}")).andExpect(status().isOk());
        assertThat(checkout(key, "Receiver").getResponse().getStatus()).isEqualTo(201);

        assertError(placeOrder(customer, key, order(productId, 1)), 422, "IDEMPOTENCY_KEY_REUSED", "/api/orders");
        assertThat(count("SELECT COUNT(*) FROM orders")).isEqualTo(1);
    }
}
