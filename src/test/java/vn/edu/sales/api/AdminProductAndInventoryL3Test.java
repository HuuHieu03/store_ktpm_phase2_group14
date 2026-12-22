package vn.edu.sales.api;

import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MvcResult;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.support.MemberAApiTestSupport;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class AdminProductAndInventoryL3Test extends MemberAApiTestSupport {
    @Autowired
    JdbcTemplate jdbc;

    @Test
    void concurrentAdminPutWithSameVersionAllowsOneSuccessAndRejectsSecondWith409() throws Exception {
        createUser("admin-l3-1@example.test", Role.ADMIN);
        createUser("admin-l3-2@example.test", Role.ADMIN);
        String admin1 = login("admin-l3-1@example.test", ORIGINAL);
        String admin2 = login("admin-l3-2@example.test", ORIGINAL);

        MvcResult created = mvc.perform(post("/api/products")
                        .header("Authorization", "Bearer " + admin1)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of(
                                "sku", "L3-CONC-01",
                                "name", "Initial Name",
                                "description", "Initial Desc",
                                "price", 100000,
                                "stockQuantity", 15
                        ))))
                .andExpect(status().isCreated())
                .andReturn();
        JsonNode product = payload(created);
        long id = product.get("id").asLong();
        long initialVersion = product.get("version").asLong();

        CountDownLatch ready = new CountDownLatch(2);
        CountDownLatch start = new CountDownLatch(1);
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            Future<Integer> r1 = pool.submit(() -> {
                ready.countDown();
                start.await(5, TimeUnit.SECONDS);
                return mvc.perform(put("/api/products/{id}", id)
                                .header("Authorization", "Bearer " + admin1)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body(Map.of(
                                        "name", "Winner Admin 1",
                                        "description", "Updated 1",
                                        "price", 120000,
                                        "version", initialVersion
                                ))))
                        .andReturn().getResponse().getStatus();
            });
            Future<Integer> r2 = pool.submit(() -> {
                ready.countDown();
                start.await(5, TimeUnit.SECONDS);
                return mvc.perform(put("/api/products/{id}", id)
                                .header("Authorization", "Bearer " + admin2)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(body(Map.of(
                                        "name", "Winner Admin 2",
                                        "description", "Updated 2",
                                        "price", 150000,
                                        "version", initialVersion
                                ))))
                        .andReturn().getResponse().getStatus();
            });
            assertThat(ready.await(5, TimeUnit.SECONDS)).isTrue();
            start.countDown();
            List<Integer> statuses = List.of(r1.get(10, TimeUnit.SECONDS), r2.get(10, TimeUnit.SECONDS));
            assertThat(statuses).containsExactlyInAnyOrder(200, 409);
        } finally {
            pool.shutdownNow();
        }

        JsonNode after = payload(mvc.perform(get("/api/products/{id}", id))
                .andExpect(status().isOk())
                .andReturn());
        assertThat(after.get("version").asLong()).isEqualTo(initialVersion + 1);
        assertThat(after.get("stockQuantity").asInt()).isEqualTo(15);
    }

    @Test
    void putRequiresVersionAndCannotOverwriteStockAndPatchStockIsRemoved() throws Exception {
        createUser("admin-l3-put@example.test", Role.ADMIN);
        String admin = login("admin-l3-put@example.test", ORIGINAL);

        MvcResult created = mvc.perform(post("/api/products")
                        .header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of(
                                "sku", "L3-LOCK-01",
                                "name", "Stock Locked",
                                "description", "",
                                "price", 50000,
                                "stockQuantity", 10
                        ))))
                .andExpect(status().isCreated())
                .andReturn();
        long id = payload(created).get("id").asLong();
        long version = payload(created).get("version").asLong();

        // Missing version is rejected with 400
        mvc.perform(put("/api/products/{id}", id)
                        .header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of("name", "No Version", "description", "", "price", 60000))))
                .andExpect(status().isBadRequest());

        // Even if stockQuantity is sent in JSON, PUT ignores it and preserves stock = 10
        mvc.perform(put("/api/products/{id}", id)
                        .header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of("name", "Price Updated", "description", "Desc", "price", 60000, "version", version, "stockQuantity", 999))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.stockQuantity").value(10))
                .andExpect(jsonPath("$.price").value(60000));

        // PATCH /api/products/{id}/stock is removed (405 Method Not Allowed or 404 Not Found)
        int patchStatus = mvc.perform(patch("/api/products/{id}/stock", id)
                        .header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"stockQuantity\":999}"))
                .andReturn().getResponse().getStatus();
        assertThat(patchStatus).isIn(404, 405);
        assertThat(jdbc.queryForObject("SELECT stock_quantity FROM products WHERE id=?", Integer.class, id)).isEqualTo(10);
    }

    @Test
    void inventoryHistoryIsPaginatedAndRejectsInvalidPagination() throws Exception {
        createUser("admin-l3-inv@example.test", Role.ADMIN);
        String admin = login("admin-l3-inv@example.test", ORIGINAL);

        MvcResult created = mvc.perform(post("/api/products")
                        .header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(Map.of(
                                "sku", "L3-INV-PAGE",
                                "name", "Paged Inventory",
                                "description", "",
                                "price", 25000,
                                "stockQuantity", 10
                        ))))
                .andExpect(status().isCreated())
                .andReturn();
        long id = payload(created).get("id").asLong();

        // 1 OPENING_BALANCE + 44 adjustments = 45 movements
        for (int i = 1; i <= 44; i++) {
            mvc.perform(post("/api/admin/products/{id}/inventory/adjustments", id)
                            .header("Authorization", "Bearer " + admin)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(body(Map.of("quantityChange", 1, "note", "Adj #" + i))))
                    .andExpect(status().isCreated());
        }

        Set<Long> seenIds = new HashSet<>();
        List<Long> orderedIds = new ArrayList<>();

        for (int p = 0; p < 3; p++) {
            JsonNode page = payload(mvc.perform(get("/api/admin/products/{id}/inventory", id)
                            .header("Authorization", "Bearer " + admin)
                            .param("page", String.valueOf(p))
                            .param("size", "20"))
                    .andExpect(status().isOk())
                    .andReturn());
            int expectedCount = (p < 2) ? 20 : 5;
            assertThat(page.get("items")).hasSize(expectedCount);
            assertThat(page.get("page").asInt()).isEqualTo(p);
            assertThat(page.get("size").asInt()).isEqualTo(20);
            assertThat(page.get("totalElements").asLong()).isEqualTo(45L);
            assertThat(page.get("totalPages").asInt()).isEqualTo(3);
            for (JsonNode item : page.get("items")) {
                long mvId = item.get("id").asLong();
                seenIds.add(mvId);
                orderedIds.add(mvId);
            }
        }

        assertThat(seenIds).hasSize(45);
        assertThat(orderedIds).isSortedAccordingTo((a, b) -> Long.compare(b, a));

        for (int[] invalid : new int[][]{{-1, 20}, {0, 0}, {0, 101}}) {
            mvc.perform(get("/api/admin/products/{id}/inventory", id)
                            .header("Authorization", "Bearer " + admin)
                            .param("page", String.valueOf(invalid[0]))
                            .param("size", String.valueOf(invalid[1])))
                    .andExpect(status().isBadRequest());
        }
    }
}
