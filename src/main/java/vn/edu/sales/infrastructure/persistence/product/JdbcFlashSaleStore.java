package vn.edu.sales.infrastructure.persistence.product;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.FlashSaleStore;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.model.FlashSale;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Objects;

@Repository
public class JdbcFlashSaleStore implements FlashSaleStore {
    private static final String SELECT = """
            SELECT s.*, p.sku, p.name, p.price, p.stock_quantity, p.status
            FROM flash_sales s JOIN products p ON p.id = s.product_id
            """;
    private static final RowMapper<FlashSale> ROW = (rs, n) -> new FlashSale(
            rs.getLong("id"), rs.getLong("product_id"), rs.getString("sku"), rs.getString("name"),
            rs.getBigDecimal("price"), rs.getInt("stock_quantity"), rs.getBigDecimal("sale_price"),
            Instant.ofEpochMilli(rs.getLong("starts_ms")), Instant.ofEpochMilli(rs.getLong("ends_ms")),
            rs.getInt("quota"), rs.getInt("sold"), rs.getBoolean("stopped"), "ACTIVE".equals(rs.getString("status")));

    private final JdbcTemplate jdbc;
    private final NamedParameterJdbcTemplate named;
    private final FlashSaleListCache publicList;

    JdbcFlashSaleStore(JdbcTemplate jdbc, FlashSaleListCache publicList) {
        this.jdbc = jdbc;
        this.publicList = publicList;
        this.named = new NamedParameterJdbcTemplate(jdbc);
    }

    @Override
    public List<FlashSale> list(Instant now, boolean includeHistory) {
        if (includeHistory) return jdbc.query(SELECT + " ORDER BY s.starts_ms DESC, s.id DESC", ROW);
        return publicList.get(now, () -> jdbc.query(SELECT + """
                WHERE s.ends_ms > ? AND s.stopped = false AND s.sold < s.quota
                  AND p.status = 'ACTIVE' AND p.price > s.sale_price AND p.stock_quantity > 0
                ORDER BY s.ends_ms, s.id
                """, ROW, now.toEpochMilli()));
    }

    @Override
    public List<FlashSale> current(List<Long> productIds, Instant now, boolean lock) {
        if (productIds.isEmpty()) return List.of();
        return named.query(SELECT + """
                WHERE s.product_id IN (:ids) AND s.stopped = false AND s.sold < s.quota
                  AND s.starts_ms <= :now AND s.ends_ms > :now
                  AND p.status = 'ACTIVE' AND s.sale_price < p.price
                ORDER BY s.product_id
                """ + (lock ? " FOR UPDATE" : ""), new MapSqlParameterSource("ids", productIds)
                .addValue("now", now.toEpochMilli()), ROW);
    }

    @Override
    public boolean overlaps(Long productId, Instant start, Instant end) {
        // The caller locks the product first. A locking read sees the latest schedule on MySQL.
        return !jdbc.queryForList("""
                SELECT id FROM flash_sales WHERE product_id = ? AND stopped = false
                AND starts_ms < ? AND ends_ms > ? FOR UPDATE
                """, Long.class, productId, end.toEpochMilli(), start.toEpochMilli()).isEmpty();
    }

    @Override
    public FlashSale insert(Long productId, BigDecimal price, Instant start, Instant end, int quota) {
        var keys = new GeneratedKeyHolder();
        named.update("""
                INSERT INTO flash_sales(product_id, sale_price, starts_ms, ends_ms, quota)
                VALUES (:product, :price, :start, :end, :quota)
                """, new MapSqlParameterSource("product", productId).addValue("price", price)
                .addValue("start", start.toEpochMilli()).addValue("end", end.toEpochMilli())
                .addValue("quota", quota), keys, new String[]{"id"});
        publicList.changed();
        return jdbc.queryForObject(SELECT + " WHERE s.id = ?", ROW, Objects.requireNonNull(keys.getKey()).longValue());
    }

    @Override
    public boolean stop(Long id, Instant now) {
        boolean stopped = jdbc.update("UPDATE flash_sales SET stopped = true WHERE id = ? AND ends_ms > ? AND stopped = false",
                id, now.toEpochMilli()) == 1;
        if (stopped) publicList.changed();
        return stopped;
    }

    @Override
    public void claim(Long saleId, Long orderId, int quantity) {
        int changed = jdbc.update("""
                UPDATE flash_sales SET sold = sold + ?
                WHERE id = ? AND stopped = false AND quota - sold >= ?
                """, quantity, saleId, quantity);
        if (changed != 1) throw new BusinessConflictException("Không còn đủ suất Flash Sale");
        jdbc.update("INSERT INTO flash_sale_orders(order_id, sale_id, quantity) VALUES(?,?,?)",
                orderId, saleId, quantity);
    }

    @Override
    public void release(Long orderId) {
        // The order and all affected products are already locked by cancellation.
        var claims = jdbc.query("SELECT sale_id, quantity FROM flash_sale_orders WHERE order_id = ?",
                (rs, n) -> new Claim(rs.getLong(1), rs.getInt(2)), orderId);
        for (Claim claim : claims) {
            jdbc.update("UPDATE flash_sales SET sold = sold - ? WHERE id = ?", claim.quantity(), claim.id());
        }
        if (claims.isEmpty()) return;
        jdbc.update("DELETE FROM flash_sale_orders WHERE order_id = ?", orderId);
        // A sold-out sale may be back. Not done for every claim: during a sale that would empty the cache all the time.
        publicList.changed();
    }

    @Override
    public int claimedBy(Long saleId, Long userId) {
        Integer units = jdbc.queryForObject("""
                SELECT COALESCE(SUM(c.quantity), 0) FROM orders o JOIN flash_sale_orders c ON c.order_id = o.id
                WHERE o.user_id = ? AND c.sale_id = ?
                """, Integer.class, userId, saleId);
        return units == null ? 0 : units;
    }

    private record Claim(long id, int quantity) {}
}
