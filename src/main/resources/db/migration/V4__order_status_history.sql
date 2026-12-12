-- L6: who moved an order to which status, when and why. Written in the same transaction as the change, so a
-- rolled-back change leaves no entry. Placing an order is not recorded here (orders.user_id/created_at already
-- say it), which keeps the hot POST /api/orders path free of an extra INSERT.
CREATE TABLE order_status_history (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    from_status ENUM('PENDING','CONFIRMED','SHIPPING','COMPLETED','CANCELLED') NOT NULL,
    to_status ENUM('PENDING','CONFIRMED','SHIPPING','COMPLETED','CANCELLED') NOT NULL,
    actor_type ENUM('CUSTOMER','ADMIN','SYSTEM') NOT NULL,
    -- NULL for SYSTEM (the job that expires stale PENDING orders).
    actor_user_id BIGINT NULL,
    reason VARCHAR(255) NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    INDEX idx_order_status_history_order (order_id, id),
    CONSTRAINT fk_order_status_history_order FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
    CONSTRAINT fk_order_status_history_actor FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;
