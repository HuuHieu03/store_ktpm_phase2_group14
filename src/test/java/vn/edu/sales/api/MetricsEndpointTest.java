package vn.edu.sales.api;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.logging.LogLevel;
import org.springframework.boot.logging.LoggingSystem;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MvcResult;
import vn.edu.sales.api.system.common.ApiErrorRecorder;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.support.MemberAApiTestSupport;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

/**
 * OBS-01, AC-6 and AC-7: after a mix of requests, /actuator/prometheus holds O-1 to O-9 with counts that match
 * what was sent, and the number of series does not grow with ids.
 * <p>
 * The BCrypt bulkhead has one permit and does not wait, so concurrent logins get 503; the auth rate limit is on, so
 * the 31st registration gets 429; the Idempotency-Key cleanup job runs every second.
 */
@AutoConfigureObservability(tracing = false)
@TestPropertySource(properties = {
        // A database of its own: a second context on the shared member-a-test database would recreate its tables
        // and drop the foreign keys the other tests rely on.
        "spring.datasource.url=jdbc:h2:mem:obs-metrics;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "app.auth-bulkhead.max-concurrent=1",
        "app.auth-bulkhead.acquire-timeout=0s",
        "app.auth-rate-limit.enabled=true",
        "app.auth-rate-limit.max-requests=30",
        "app.idempotency.cleanup-interval=PT1S"
})
class MetricsEndpointTest extends MemberAApiTestSupport {
    /** name, optional {labels} (values may hold braces, e.g. uri="/api/products/{id}"), value. */
    @Autowired
    private LoggingSystem loggingSystem;

    /** 2.000 expected 404 lines would drown the output: the knob documented in ApiErrorRecorder, for this class only. */
    @BeforeEach
    void quietErrorLines() {
        loggingSystem.setLogLevel(ApiErrorRecorder.LOGGER, LogLevel.WARN);
    }

    @AfterEach
    void restoreErrorLines() {
        loggingSystem.setLogLevel(ApiErrorRecorder.LOGGER, null);
    }

    private static final Pattern SAMPLE = Pattern.compile("^([a-zA-Z_:][a-zA-Z0-9_:]*)(\\{(.*)})? (\\S+)$");

    @Test
    @DisplayName("AC-6: O-1 to O-9 are exported and their counts match the requests sent")
    void exposesO1ToO9AfterMixedRequests() throws Exception {
        String before = scrape();

        // O-6: one miss then one hit on the product detail cache.
        long productId = createProduct(1);
        mvc.perform(get("/api/products/{id}", productId));
        mvc.perform(get("/api/products/{id}", productId));

        // O-2: one 404, one 401.
        mvc.perform(get("/api/products/{id}", 987_654));
        mvc.perform(get("/api/users/me"));

        // O-8: one order created, its retry replayed; then 409 out of stock.
        String customer = registerCustomer();
        String order = """
                {"recipientName":"Receiver","recipientPhone":"0900000000","shippingAddress":"Test address",
                 "items":[{"productId":%d,"quantity":%d}]}""";
        for (int i = 0; i < 2; i++) {
            mvc.perform(post("/api/orders").header("Authorization", "Bearer " + customer)
                    .header("Idempotency-Key", "metrics-test-1")
                    .contentType(MediaType.APPLICATION_JSON).content(order.formatted(productId, 1)));
        }
        int outOfStock = mvc.perform(post("/api/orders").header("Authorization", "Bearer " + customer)
                        .contentType(MediaType.APPLICATION_JSON).content(order.formatted(productId, 1)))
                .andReturn().getResponse().getStatus();

        // O-5 and O-2: concurrent logins against a one-permit bulkhead that never waits.
        int busy = concurrentLogins(8);
        // O-2: registrations past the limit of 30 per minute.
        int tooMany = 0;
        for (int i = 0; i < 35; i++) {
            int status = mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON).content("{}"))
                    .andReturn().getResponse().getStatus();
            if (status == 429) tooMany++;
        }
        Thread.sleep(Duration.ofMillis(2_500));   // O-9: let the cleanup job run at least once.

        String after = scrape();

        assertThat(outOfStock).isEqualTo(409);
        assertThat(busy).as("logins turned away by the bulkhead").isPositive();
        assertThat(tooMany).isPositive();

        // O-1: per-API requests with histogram buckets, tagged with the backend.
        assertThat(delta(before, after, "http_server_requests_seconds_count",
                "uri=\"/api/products/{id}\"", "status=\"200\"", "backend=\"local\"")).isEqualTo(2);
        assertThat(after).contains("http_server_requests_seconds_bucket{");
        assertThat(after.lines().filter(line -> line.startsWith("http_server_requests_seconds_bucket{"))
                .map(line -> line.replaceAll(".*le=\"([^\"]+)\".*", "$1")).distinct())
                .containsExactlyInAnyOrder("0.05", "0.1", "0.2", "0.5", "1.0", "2.0", "5.0", "+Inf");
        // O-2
        assertThat(delta(before, after, "store_api_errors_total", "code=\"RESOURCE_NOT_FOUND\"")).isEqualTo(1);
        assertThat(delta(before, after, "store_api_errors_total", "code=\"UNAUTHORIZED\"")).isEqualTo(1);
        assertThat(delta(before, after, "store_api_errors_total", "code=\"BUSINESS_CONFLICT\"")).isEqualTo(1);
        assertThat(delta(before, after, "store_api_errors_total", "code=\"SERVICE_BUSY\"")).isEqualTo(busy);
        assertThat(delta(before, after, "store_api_errors_total", "code=\"TOO_MANY_REQUESTS\"")).isEqualTo(tooMany);
        // O-3 and O-4
        assertThat(after).contains("hikaricp_connections_active{", "hikaricp_connections_pending{",
                "process_cpu_usage{", "jvm_memory_used_bytes{", "jvm_memory_max_bytes{");
        // Nothing nobody looks at
        assertThat(after).doesNotContain("tomcat_", "jvm_threads_", "jvm_classes_", "logback_", "system_cpu_");
        // O-5
        assertThat(delta(before, after, "store_auth_bulkhead_calls_total", "result=\"rejected\"")).isEqualTo(busy);
        assertThat(after).contains("store_auth_bulkhead_available{");
        // O-6: misses are the first read of the product and the read of id 987654 (not found, not cached).
        assertThat(delta(before, after, "cache_gets_total",
                "cache=\"product.details\"", "result=\"miss\"", "layer=\"memory\"")).isEqualTo(2);
        assertThat(delta(before, after, "cache_gets_total",
                "cache=\"product.details\"", "result=\"hit\"", "layer=\"memory\"")).isEqualTo(1);
        // O-7: without Redis only the rate limit counter exists, and it stays at 0.
        assertThat(delta(before, after, "store_redis_fallback_total", "component=\"rate_limit\"")).isZero();
        assertThat(after).contains("store_redis_fallback_total{");
        // O-8
        assertThat(delta(before, after, "store_orders_placed_total", "result=\"created\"")).isEqualTo(1);
        assertThat(delta(before, after, "store_orders_placed_total", "result=\"replayed\"")).isEqualTo(1);
        assertThat(after).contains("store_tx_timeouts_total{");
        // O-9
        assertThat(sum(after, "tasks_scheduled_execution_seconds_count",
                "code_function=\"deleteExpiredKeys\"", "outcome=\"SUCCESS\"")).isPositive();
        assertThat(after).contains("store_data_mismatch{", "check=\"stock\"", "check=\"total\"", "check=\"restore\"",
                "check=\"quota\"");
        // Readiness (mục 3.2 của plan)
        assertThat(sum(after, "store_readiness")).isEqualTo(1);
        assertThat(sum(after, "store_db_reachable")).isEqualTo(1);
    }

    @Test
    @DisplayName("AC-7: 1.000 different ids do not add series; each API is one path template")
    void seriesDoNotGrowWithIds() throws Exception {
        String customer = registerCustomer();
        mvc.perform(get("/api/products/{id}", 1_000_000));
        mvc.perform(get("/api/orders/{id}", 1_000_000).header("Authorization", "Bearer " + customer));
        long seriesBefore = series(scrape(), "http_server_requests_seconds_count");

        for (int id = 1; id <= 1_000; id++) {
            mvc.perform(get("/api/products/{id}", 2_000_000 + id));
            mvc.perform(get("/api/orders/{id}", 2_000_000 + id).header("Authorization", "Bearer " + customer));
        }
        String after = scrape();

        assertThat(series(after, "http_server_requests_seconds_count")).isEqualTo(seriesBefore);
        assertThat(after).doesNotContain("uri=\"/api/products/2000001\"").doesNotContain("uri=\"/api/orders/2000001\"");
    }

    private long createProduct(int stock) throws Exception {
        createUser("admin-metrics@example.test", Role.ADMIN);
        String admin = login("admin-metrics@example.test", ORIGINAL);
        MvcResult created = mvc.perform(post("/api/products").header("Authorization", "Bearer " + admin)
                        .contentType(MediaType.APPLICATION_JSON).content(body(Map.of(
                                "sku", "OBS-METRICS-1", "name", "Metrics", "description", "test only",
                                "price", 1000, "stockQuantity", stock))))
                .andReturn();
        return payload(created).get("id").asLong();
    }

    private int concurrentLogins(int count) throws Exception {
        CountDownLatch start = new CountDownLatch(1);
        List<Future<Integer>> results = new ArrayList<>();
        try (var pool = Executors.newFixedThreadPool(count)) {
            for (int i = 0; i < count; i++) {
                results.add(pool.submit(() -> {
                    start.await();
                    return mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                                    .content(body(Map.of("email", EMAIL, "password", ORIGINAL))))
                            .andReturn().getResponse().getStatus();
                }));
            }
            start.countDown();
            int busy = 0;
            for (Future<Integer> result : results) {
                if (result.get() == 503) busy++;
            }
            return busy;
        }
    }

    private String scrape() throws Exception {
        MvcResult result = mvc.perform(get("/actuator/prometheus")).andReturn();
        assertThat(result.getResponse().getStatus()).isEqualTo(200);
        return result.getResponse().getContentAsString();
    }

    private static double delta(String before, String after, String name, String... labels) {
        return sum(after, name, labels) - sum(before, name, labels);
    }

    /** Sum of the samples of {@code name} whose labels contain every given {@code key="value"}. */
    private static double sum(String exposition, String name, String... labels) {
        double total = 0;
        for (String line : exposition.split("\n")) {
            Matcher sample = SAMPLE.matcher(line);
            if (!sample.find() || !sample.group(1).equals(name)) continue;
            String found = sample.group(3) == null ? "" : sample.group(3);
            boolean all = true;
            for (String label : labels) all &= found.contains(label);
            if (all) total += Double.parseDouble(sample.group(4));
        }
        return total;
    }

    private static long series(String exposition, String name) {
        return exposition.lines().filter(line -> line.startsWith(name + "{"))
                .filter(line -> line.contains("uri=\"/api/")).count();
    }
}
