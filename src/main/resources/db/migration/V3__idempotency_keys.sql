-- CONC-03 / Q4: one row per (customer, Idempotency-Key) on POST /api/orders and POST /api/cart/checkout.
-- The row is written in the same transaction as the order, so a failed or interrupted order leaves no key
-- behind and a retry is processed as new. The primary key is the shared lock that makes two concurrent
-- requests with the same key (even on two backends) wait for each other instead of creating two orders.
CREATE TABLE idempotency_keys (
    user_id BIGINT NOT NULL,
    -- ascii_bin: keys are compared byte for byte; the default *_ci collation would treat "Ab" and "ab" as equal.
    idem_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    -- SHA-256 hex of the normalized request body; same key with another body is rejected with 422.
    request_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    order_id BIGINT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id, idem_key),
    INDEX idx_idempotency_keys_created_at (created_at),
    CONSTRAINT fk_idempotency_keys_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_idempotency_keys_order FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
) ENGINE=InnoDB;
