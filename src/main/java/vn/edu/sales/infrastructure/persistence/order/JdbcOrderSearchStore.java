package vn.edu.sales.infrastructure.persistence.order;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.OrderSearchStore;
import vn.edu.sales.domain.model.OrderStatus;

import java.util.ArrayList;
import java.util.List;

@Repository
public class JdbcOrderSearchStore implements OrderSearchStore {
    private final JdbcTemplate jdbc;

    public JdbcOrderSearchStore(JdbcTemplate jdbc) { this.jdbc = jdbc; }

    @Override
    public Result search(Long customerUserId, OrderStatus status, String code, int page, int size) {
        if (page < 0 || size < 1 || size > 100) {
            throw new IllegalArgumentException("page phải >= 0, size từ 1 đến 100");
        }
        StringBuilder where = new StringBuilder(" WHERE 1=1");
        List<Object> params = new ArrayList<>();
        if (customerUserId != null) {
            where.append(" AND user_id = ?");
            params.add(customerUserId);
        }
        if (status != null) {
            where.append(" AND status = ?");
            params.add(status.name());
        }
        String query = code == null ? "" : code.trim();
        if (!query.isEmpty()) {
            where.append(" AND order_code LIKE ?");
            params.add("%" + query + "%");
        }

        Long total = jdbc.queryForObject("SELECT COUNT(*) FROM orders" + where, Long.class, params.toArray());
        List<Object> pageParams = new ArrayList<>(params);
        pageParams.add(size);
        pageParams.add((long) page * size);
        List<Long> ids = jdbc.query(
                "SELECT id FROM orders" + where + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                (rs, row) -> rs.getLong(1), pageParams.toArray());
        return new Result(ids, total == null ? 0 : total);
    }
}
