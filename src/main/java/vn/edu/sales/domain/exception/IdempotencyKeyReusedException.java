package vn.edu.sales.domain.exception;

/** The same Idempotency-Key was sent again with a different request body. */
public class IdempotencyKeyReusedException extends RuntimeException {
    public IdempotencyKeyReusedException(String message) {
        super(message);
    }
}
