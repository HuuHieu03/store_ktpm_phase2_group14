package vn.edu.sales.domain.exception;

/** The order is no longer in the status the caller based their decision on. */
public class OrderStateChangedException extends RuntimeException {
    public OrderStateChangedException(String message) {
        super(message);
    }
}
