package vn.edu.sales.infrastructure.persistence.order;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.CartStore;

import java.util.List;

@Repository
public class JdbcCartStore implements CartStore {
    private static final String SELECT = "SELECT p.id AS product_id,p.sku,p.name,p.price,p.stock_quantity," +
            "p.status,ci.quantity FROM cart_items ci JOIN products p ON p.id=ci.product_id " +
            "WHERE ci.user_id=? ORDER BY p.id";
    private static final RowMapper<Line> MAPPER = (rs, row) -> new Line(
            rs.getLong("product_id"), rs.getString("sku"), rs.getString("name"),
            rs.getBigDecimal("price"), rs.getInt("stock_quantity"), rs.getString("status"),
            rs.getInt("quantity"), null);
    private final JdbcTemplate jdbc;

    public JdbcCartStore(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    @Override
    public List<Line> findByUser(Long userId) { return jdbc.query(SELECT, MAPPER, userId); }

    @Override
    public List<Line> findByUserForUpdate(Long userId) {
        return jdbc.query(SELECT + " FOR UPDATE", MAPPER, userId);
    }

    /**
     * Sets the line's quantity in one atomic statement (spec L4). Counting first and then inserting let two
     * simultaneous requests both see no line and both insert; the second failed on the primary key (409).
     * The quantity is bound twice instead of using VALUES(quantity): MySQL 8.0.20+ deprecates VALUES() here,
     * and H2 does not understand the newer row alias syntax.
     */
    @Override
    public void put(Long userId, Long productId, int quantity) {
        jdbc.update("INSERT INTO cart_items(user_id,product_id,quantity) VALUES(?,?,?) " +
                "ON DUPLICATE KEY UPDATE quantity=?,updated_at=CURRENT_TIMESTAMP",
                userId, productId, quantity, quantity);
    }

    @Override
    public void remove(Long userId, Long productId) {
        jdbc.update("DELETE FROM cart_items WHERE user_id=? AND product_id=?", userId, productId);
    }

    @Override
    public void clear(Long userId) { jdbc.update("DELETE FROM cart_items WHERE user_id=?", userId); }
}
