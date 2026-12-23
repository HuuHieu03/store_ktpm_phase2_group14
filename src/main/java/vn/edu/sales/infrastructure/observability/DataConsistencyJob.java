package vn.edu.sales.infrastructure.observability;

import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Compares stock, order totals and Flash Sale units with the records they come from, and exports the number of rows
 * that disagree as {@code store.data.mismatch}. Always 0 unless the code or somebody with database access broke them.
 * <p>
 * Read only, one statement per check, so orders placed meanwhile are seen whole or not at all. Every backend runs it;
 * the alert fires on any of them. A check that could not run shows no value, never the 0 of an earlier run.
 */
@Component
public class DataConsistencyJob {
    private static final Logger log = LoggerFactory.getLogger(DataConsistencyJob.class);
    private static final Map<String, String> CHECKS = new LinkedHashMap<>();

    static {
        // Stock equals the sum of its movements.
        CHECKS.put("stock", """
                SELECT COUNT(*) FROM products p WHERE p.stock_quantity <>
                  (SELECT COALESCE(SUM(m.quantity_change), 0) FROM inventory_movements m WHERE m.product_id = p.id)
                """);
        // An order costs what its items cost.
        CHECKS.put("total", """
                SELECT COUNT(*) FROM orders o WHERE o.total_amount <>
                  (SELECT COALESCE(SUM(i.unit_price * i.quantity), 0) FROM order_items i WHERE i.order_id = o.id)
                """);
        // A live order took its units once, a cancelled one gave them back once. "stock" cannot see units given back
        // twice: stock and movements then grow together.
        CHECKS.put("restore", """
                SELECT COUNT(*) FROM order_items i JOIN orders o ON o.id = i.order_id WHERE
                  (SELECT COALESCE(SUM(m.quantity_change), 0) FROM inventory_movements m
                   WHERE m.order_id = i.order_id AND m.product_id = i.product_id)
                  <> CASE WHEN o.status = 'CANCELLED' THEN 0 ELSE -i.quantity END
                """);
        // Units sold in a Flash Sale are the units in its orders.
        CHECKS.put("quota", """
                SELECT COUNT(*) FROM flash_sales s WHERE s.sold <>
                  (SELECT COALESCE(SUM(c.quantity), 0) FROM flash_sale_orders c WHERE c.sale_id = s.id)
                """);
    }

    private final JdbcTemplate jdbc;
    private final Map<String, Double> mismatches = new ConcurrentHashMap<>();

    public DataConsistencyJob(JdbcTemplate shared, MeterRegistry registry,
                              @Value("${app.data-check.timeout:10s}") Duration timeout) {
        // Its own template: the timeout must not reach the statements of the application.
        this.jdbc = new JdbcTemplate(shared.getDataSource());
        this.jdbc.setQueryTimeout((int) Math.max(1, timeout.toSeconds()));
        for (String check : CHECKS.keySet()) {
            mismatches.put(check, Double.NaN);
            Gauge.builder("store.data.mismatch", mismatches, found -> found.get(check))
                    .description("Rows that disagree with the records they come from; no value when the check could not run")
                    .tag("check", check).register(registry);
        }
    }

    @Scheduled(initialDelayString = "${app.data-check.initial-delay:PT30S}",
            fixedDelayString = "${app.data-check.interval:PT5M}")
    public void compare() {
        RuntimeException failure = null;
        for (Map.Entry<String, String> check : CHECKS.entrySet()) {
            try {
                Long found = jdbc.queryForObject(check.getValue(), Long.class);
                mismatches.put(check.getKey(), found == null ? Double.NaN : found);
                if (found != null && found > 0) log.error("Data check {}: {} rows disagree", check.getKey(), found);
            } catch (RuntimeException exception) {
                mismatches.put(check.getKey(), Double.NaN);
                failure = exception;
            }
        }
        // Rethrown so that the job shows up as failed among the scheduled jobs.
        if (failure != null) throw failure;
    }
}
