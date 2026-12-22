package vn.edu.sales.infrastructure.persistence;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.stereotype.Component;
import org.springframework.transaction.CannotCreateTransactionException;
import org.springframework.transaction.TransactionTimedOutException;
import org.springframework.transaction.support.TransactionTemplate;
import vn.edu.sales.application.port.out.TransactionRunner;
import vn.edu.sales.domain.exception.ServiceBusyException;

import java.sql.SQLTimeoutException;
import java.time.Duration;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

@Component
public class SpringTransactionRunner implements TransactionRunner {
    static final String BUSY_MESSAGE =
            "Hệ thống đang bận, yêu cầu chưa được thực hiện; vui lòng gửi lại sau (nếu đặt hàng, dùng lại Idempotency-Key cũ)";

    private final TransactionTemplate transactionTemplate;
    private final Map<Integer, TransactionTemplate> timedTemplates = new ConcurrentHashMap<>();
    private final Counter noConnection;
    private final Counter deadline;

    public SpringTransactionRunner(TransactionTemplate transactionTemplate, MeterRegistry registry) {
        this.transactionTemplate = transactionTemplate;
        // Every write turned into 503 SERVICE_BUSY by the deadline (OBS-01, O-8): no connection in time, or the
        // transaction/statement ran out of time (typically stuck behind a hot row lock).
        this.noConnection = timeouts(registry, "no_connection");
        this.deadline = timeouts(registry, "deadline");
    }

    private static Counter timeouts(MeterRegistry registry, String reason) {
        return Counter.builder("store.tx.timeouts")
                .description("Timed write transactions turned into 503 SERVICE_BUSY")
                .tag("reason", reason)
                .register(registry);
    }

    @Override
    public <T> T execute(Supplier<T> work) {
        return transactionTemplate.execute(status -> work.get());
    }

    @Override
    public <T> T execute(Duration timeout, Supplier<T> work) {
        int seconds = (int) Math.max(1, timeout.toSeconds());
        TransactionTemplate template = timedTemplates.computeIfAbsent(seconds, key -> {
            TransactionTemplate timed = new TransactionTemplate(
                    transactionTemplate.getTransactionManager(), transactionTemplate);
            // Spring turns the deadline into a per-statement query timeout (JDBC and Hibernate alike),
            // so a request stuck behind a hot row lock fails after `timeout` instead of InnoDB's 50 s.
            timed.setTimeout(key);
            return timed;
        });
        try {
            return template.execute(status -> work.get());
        } catch (CannotCreateTransactionException exception) {
            noConnection.increment();
            throw new ServiceBusyException(BUSY_MESSAGE);
        } catch (RuntimeException exception) {
            if (isTimeout(exception)) {
                deadline.increment();
                throw new ServiceBusyException(BUSY_MESSAGE);
            }
            throw exception;
        }
    }

    static boolean isTimeout(Throwable failure) {
        for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
            if (cause instanceof TransactionTimedOutException || cause instanceof QueryTimeoutException
                    || cause instanceof SQLTimeoutException
                    || cause instanceof jakarta.persistence.QueryTimeoutException) {
                return true;
            }
            // Hibernate reports an expired transaction deadline as a plain TransactionException.
            if (cause instanceof org.hibernate.TransactionException
                    && String.valueOf(cause.getMessage()).contains("timeout expired")) {
                return true;
            }
            if (cause.getCause() == cause) break;
        }
        return false;
    }
}
