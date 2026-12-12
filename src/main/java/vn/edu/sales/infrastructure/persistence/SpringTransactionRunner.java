package vn.edu.sales.infrastructure.persistence;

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

    public SpringTransactionRunner(TransactionTemplate transactionTemplate) {
        this.transactionTemplate = transactionTemplate;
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
            throw new ServiceBusyException(BUSY_MESSAGE);
        } catch (RuntimeException exception) {
            if (isTimeout(exception)) throw new ServiceBusyException(BUSY_MESSAGE);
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
