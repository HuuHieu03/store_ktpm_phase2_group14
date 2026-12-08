package vn.edu.sales.application.port.out;

import java.time.Duration;
import java.util.Optional;

/** Remembers which order a customer's Idempotency-Key produced (CONC-03). */
public interface IdempotencyStore {
    /**
     * Inserts the key unless it already exists. Must run inside the order transaction: if another
     * transaction holds the same key uncommitted, this call waits for it to finish.
     *
     * @return true if the key is new and the caller may place the order
     */
    boolean claim(Long userId, String key, String requestHash);

    /** Links a claimed key to the order created in the same transaction. */
    void attachOrder(Long userId, String key, Long orderId);

    /** Plain read; call it outside the order transaction so it sees the latest committed row. */
    Optional<Entry> find(Long userId, String key);

    /** Deletes keys older than {@code age}; a retry after that is treated as a new order. */
    int deleteOlderThan(Duration age);

    record Entry(String requestHash, Long orderId) {
    }
}
