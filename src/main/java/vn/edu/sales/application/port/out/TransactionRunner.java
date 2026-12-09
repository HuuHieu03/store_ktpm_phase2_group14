package vn.edu.sales.application.port.out;

import java.time.Duration;
import java.util.function.Supplier;

public interface TransactionRunner {
    <T> T execute(Supplier<T> work);

    /**
     * Runs {@code work} in a transaction that gives up after {@code timeout}. A timed-out or unavailable
     * database surfaces as {@code ServiceBusyException} (HTTP 503) and everything is rolled back, so the
     * client can safely retry. If a transaction is already active, the work joins it and the outer
     * transaction's timeout applies.
     */
    default <T> T execute(Duration timeout, Supplier<T> work) {
        return execute(work);
    }
}
