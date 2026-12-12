package vn.edu.sales.api;

import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.infrastructure.persistence.order.StalePendingOrderJob;
import vn.edu.sales.support.MemberAApiTestSupport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// L6: cancelling and moving orders through their statuses.
class OrderStatusApiTest extends MemberAApiTestSupport {
    @Autowired private ObjectProvider<StalePendingOrderJob> expiryJob;
    private String admin;
    private String otherAdmin;
    private String customer;
    private Long adminId;
    private Long customerId;
    private long productId;

    @BeforeEach
    void prepare() throws Exception {
        adminId = createUser("binh@example.test", Role.ADMIN);
        createUser("chi@example.test", Role.ADMIN);
        admin = login("binh@example.test", ORIGINAL);
        otherAdmin = login("chi@example.test", ORIGINAL);
        customer = registerCustomer();
        customerId = users.findByEmail(EMAIL).orElseThrow().id();
        productId = payload(mvc.perform(post("/api/products").header("Authorization", "Bearer " + admin)
                .contentType(MediaType.APPLICATION_JSON).content("""
                {"sku":"L6-1","name":"L6 product","price":100.00,"stockQuantity":10}
                """)).andExpect(status().isCreated()).andReturn()).path("id").asLong();
    }

    private long placeOrder() throws Exception {
        return payload(mvc.perform(post("/api/orders").header("Authorization", "Bearer " + customer)
                .contentType(MediaType.APPLICATION_JSON).content("""
                {"recipientName":"Receiver","recipientPhone":"0900000000","shippingAddress":"Test address",
                 "items":[{"productId":%d,"quantity":3}]}
                """.formatted(productId))).andExpect(status().isCreated()).andReturn()).path("id").asLong();
    }

    private MvcResult cancel(long order) throws Exception {
        return mvc.perform(patch("/api/orders/{id}/cancel", order).header("Authorization", "Bearer " + customer))
                .andReturn();
    }

    private MvcResult change(String token, long order, String body) throws Exception {
        return mvc.perform(patch("/api/admin/orders/{id}/status", order).header("Authorization", "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON).content(body)).andReturn();
    }

    private JsonNode history(long order) throws Exception {
        return payload(mvc.perform(get("/api/admin/orders/{id}/history", order)
                .header("Authorization", "Bearer " + admin)).andExpect(status().isOk()).andReturn());
    }

    private String orderStatus(long order) {
        return jdbc.queryForObject("SELECT status FROM orders WHERE id=?", String.class, order);
    }

    private int stock() {
        return jdbc.queryForObject("SELECT stock_quantity FROM products WHERE id=?", Integer.class, productId);
    }

    private int reversals() {
        return jdbc.queryForObject("SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE_REVERSAL'",
                Integer.class);
    }

    @Test
    void cancellingTwiceGivesTheSameAnswerAndRestoresStockOnce() throws Exception {
        long order = placeOrder();

        MvcResult first = cancel(order);
        MvcResult retry = cancel(order);

        assertThat(first.getResponse().getStatus()).isEqualTo(200);
        assertThat(retry.getResponse().getStatus()).isEqualTo(200);
        assertThat(payload(first).path("status").asText()).isEqualTo("CANCELLED");
        assertThat(payload(retry)).isEqualTo(payload(first));
        assertThat(stock()).isEqualTo(10);
        assertThat(reversals()).isEqualTo(1);
        assertThat(history(order)).hasSize(2);
    }

    @Test
    void customerStillCannotCancelAConfirmedOrder() throws Exception {
        long order = placeOrder();
        change(admin, order, "{\"status\":\"CONFIRMED\"}");

        assertError(cancel(order), 409, "BUSINESS_CONFLICT", "/api/orders/" + order + "/cancel");

        assertThat(orderStatus(order)).isEqualTo("CONFIRMED");
        assertThat(stock()).isEqualTo(7);
    }

    @Test
    void adminDecidingOnAnOutdatedPageIsToldToReload() throws Exception {
        long order = placeOrder();
        change(otherAdmin, order, "{\"status\":\"CONFIRMED\",\"expectedStatus\":\"PENDING\"}");

        MvcResult stale = change(admin, order, "{\"status\":\"CANCELLED\",\"expectedStatus\":\"PENDING\"}");

        assertError(stale, 409, "ORDER_STATE_CHANGED", "/api/admin/orders/" + order + "/status");
        assertThat(payload(stale).path("message").asText()).contains("CONFIRMED");
        assertThat(orderStatus(order)).isEqualTo("CONFIRMED");
        assertThat(stock()).isEqualTo(7);
        assertThat(history(order)).hasSize(2);
    }

    @Test
    void expectedStatusIsOptionalAndAcceptedWhenItMatches() throws Exception {
        long order = placeOrder();

        assertThat(change(admin, order, "{\"status\":\"CONFIRMED\"}").getResponse().getStatus()).isEqualTo(200);
        assertThat(change(admin, order, "{\"status\":\"CANCELLED\",\"expectedStatus\":\"CONFIRMED\"}")
                .getResponse().getStatus()).isEqualTo(200);
        // Two admins agreeing is not a conflict.
        assertThat(change(otherAdmin, order, "{\"status\":\"CANCELLED\",\"expectedStatus\":\"CONFIRMED\"}")
                .getResponse().getStatus()).isEqualTo(200);

        assertThat(stock()).isEqualTo(10);
        assertThat(reversals()).isEqualTo(1);
    }

    @Test
    void historyAnswersWhoDidWhatAndWhy() throws Exception {
        long order = placeOrder();
        change(admin, order, "{\"status\":\"CONFIRMED\",\"reason\":\"Đã gọi khách\"}");
        // An invalid step leaves no trace.
        assertThat(change(admin, order, "{\"status\":\"COMPLETED\"}").getResponse().getStatus()).isEqualTo(409);
        change(admin, order, "{\"status\":\"SHIPPING\"}");
        change(admin, order, "{\"status\":\"COMPLETED\"}");

        JsonNode entries = history(order);

        assertThat(entries).extracting(entry -> entry.path("toStatus").asText())
                .containsExactly("PENDING", "CONFIRMED", "SHIPPING", "COMPLETED");
        assertThat(entries.get(0).path("fromStatus").isNull()).isTrue();
        assertThat(entries.get(0).path("actorType").asText()).isEqualTo("CUSTOMER");
        assertThat(entries.get(0).path("actorUserId").asLong()).isEqualTo(customerId);
        assertThat(entries.get(1).path("fromStatus").asText()).isEqualTo("PENDING");
        assertThat(entries.get(1).path("actorType").asText()).isEqualTo("ADMIN");
        assertThat(entries.get(1).path("actorUserId").asLong()).isEqualTo(adminId);
        assertThat(entries.get(1).path("reason").asText()).isEqualTo("Đã gọi khách");
        assertThat(entries.get(2).path("reason").isNull()).isTrue();
        assertThat(entries.get(3).path("changedAt").asText()).isNotBlank();
    }

    @Test
    void historyIsForAdminsAndExistingOrdersOnly() throws Exception {
        long order = placeOrder();

        mvc.perform(get("/api/admin/orders/{id}/history", order).header("Authorization", "Bearer " + customer))
                .andExpect(status().isForbidden());
        mvc.perform(get("/api/admin/orders/{id}/history", order)).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/admin/orders/{id}/history", 999_999).header("Authorization", "Bearer " + admin))
                .andExpect(status().isNotFound());
    }

    @Test
    void invalidExpectedStatusOrTooLongReasonIsRejected() throws Exception {
        long order = placeOrder();

        assertThat(change(admin, order, "{\"status\":\"CONFIRMED\",\"expectedStatus\":\"NOPE\"}")
                .getResponse().getStatus()).isEqualTo(400);
        assertThat(change(admin, order, "{\"status\":\"CONFIRMED\",\"reason\":\"" + "x".repeat(256) + "\"}")
                .getResponse().getStatus()).isEqualTo(400);
        assertThat(orderStatus(order)).isEqualTo("PENDING");
    }

    @Test
    void expiryJobIsOffUnlessEnabled() {
        assertThat(expiryJob.getIfAvailable()).isNull();
    }
}
