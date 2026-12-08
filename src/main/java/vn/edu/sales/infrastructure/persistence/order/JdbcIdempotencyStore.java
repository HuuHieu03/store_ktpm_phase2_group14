package vn.edu.sales.infrastructure.persistence.order;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.IdempotencyStore;

import java.time.Duration;
import java.util.Optional;

@Repository
public class JdbcIdempotencyStore implements IdempotencyStore {
    private final JdbcTemplate jdbc;

    public JdbcIdempotencyStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public boolean claim(Long userId, String key, String requestHash) {
        // INSERT IGNORE instead of catching a duplicate-key exception: the exception would mark the
        // surrounding transaction rollback-only. On InnoDB a duplicate of an uncommitted row blocks here
        // until that transaction commits (returns 0) or rolls back (our insert then succeeds).
        return jdbc.update("INSERT IGNORE INTO idempotency_keys(user_id, idem_key, request_hash) VALUES (?,?,?)",
                userId, key, requestHash) == 1;
    }

    @Override
    public void attachOrder(Long userId, String key, Long orderId) {
        int updated = jdbc.update("UPDATE idempotency_keys SET order_id=? WHERE user_id=? AND idem_key=?",
                orderId, userId, key);
        if (updated != 1) throw new IllegalStateException("Idempotency key was not claimed in this transaction");
    }

    @Override
    public Optional<Entry> find(Long userId, String key) {
        return jdbc.query("SELECT request_hash, order_id FROM idempotency_keys WHERE user_id=? AND idem_key=?",
                (rs, row) -> new Entry(rs.getString("request_hash"), rs.getObject("order_id", Long.class)),
                userId, key).stream().findFirst();
    }

    @Override
    public int deleteOlderThan(Duration age) {
        // The cutoff is computed by the database so it uses the same clock as created_at.
        return jdbc.update("DELETE FROM idempotency_keys WHERE created_at < TIMESTAMPADD(SECOND, ?, CURRENT_TIMESTAMP)",
                -age.toSeconds());
    }
}
