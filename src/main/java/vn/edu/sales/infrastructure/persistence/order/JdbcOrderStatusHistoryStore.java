package vn.edu.sales.infrastructure.persistence.order;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.OrderStatusHistoryStore;
import vn.edu.sales.domain.model.OrderActor;
import vn.edu.sales.domain.model.OrderStatus;

import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.util.List;

@Repository
public class JdbcOrderStatusHistoryStore implements OrderStatusHistoryStore {
    private final JdbcTemplate jdbc;

    public JdbcOrderStatusHistoryStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public void record(Long orderId, OrderStatus from, OrderStatus to, OrderActor actor, Long actorUserId,
                       String reason) {
        // Application clock like orders.created_at, so both appear on one consistent timeline.
        jdbc.update("INSERT INTO order_status_history(order_id,from_status,to_status,actor_type,actor_user_id,"
                        + "reason,created_at) VALUES(?,?,?,?,?,?,?)",
                orderId, from.name(), to.name(), actor.name(), actorUserId, reason,
                Timestamp.valueOf(LocalDateTime.now()));
    }

    @Override
    public List<Change> findByOrderId(Long orderId) {
        return jdbc.query("SELECT from_status,to_status,actor_type,actor_user_id,reason,created_at "
                        + "FROM order_status_history WHERE order_id=? ORDER BY id",
                (rs, row) -> new Change(OrderStatus.valueOf(rs.getString("from_status")),
                        OrderStatus.valueOf(rs.getString("to_status")), OrderActor.valueOf(rs.getString("actor_type")),
                        rs.getObject("actor_user_id", Long.class), rs.getString("reason"),
                        rs.getTimestamp("created_at").toLocalDateTime()),
                orderId);
    }
}
