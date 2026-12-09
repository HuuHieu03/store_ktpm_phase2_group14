package vn.edu.sales.domain.exception;

/** A request with the same Idempotency-Key is still being processed; the client should retry later. */
public class RequestInProgressException extends RuntimeException {
    public RequestInProgressException(String message) {
        super(message);
    }
}
