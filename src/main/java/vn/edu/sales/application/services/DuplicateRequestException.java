package vn.edu.sales.application.services;

/**
 * Thrown inside the order transaction when the Idempotency-Key already exists. It rolls the (empty)
 * transaction back; the caller catches it OUTSIDE the transaction and replays the stored order. Reading
 * the stored order inside the transaction would use the REPEATABLE READ snapshot taken before the other
 * request committed, and would not see that order.
 */
class DuplicateRequestException extends RuntimeException {
    private final Long userId;
    private final String key;
    private final String requestHash;

    DuplicateRequestException(Long userId, String key, String requestHash) {
        super("Duplicate Idempotency-Key", null, false, false);
        this.userId = userId;
        this.key = key;
        this.requestHash = requestHash;
    }

    Long userId() { return userId; }

    String key() { return key; }

    String requestHash() { return requestHash; }
}
