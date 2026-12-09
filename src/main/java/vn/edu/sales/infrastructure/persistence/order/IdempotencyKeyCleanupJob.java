package vn.edu.sales.infrastructure.persistence.order;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.IdempotencyStore;

import java.time.Duration;

/** Keeps idempotency_keys small. Running on every backend at once is harmless: the DELETE is idempotent. */
@Component
public class IdempotencyKeyCleanupJob {
    private static final Logger log = LoggerFactory.getLogger(IdempotencyKeyCleanupJob.class);
    private final IdempotencyStore store;
    private final Duration retention;

    public IdempotencyKeyCleanupJob(IdempotencyStore store,
                                    @Value("${app.idempotency.retention:24h}") Duration retention) {
        this.store = store;
        this.retention = retention;
    }

    @Scheduled(initialDelayString = "${app.idempotency.cleanup-interval:PT1H}",
            fixedDelayString = "${app.idempotency.cleanup-interval:PT1H}")
    public void deleteExpiredKeys() {
        int deleted = store.deleteOlderThan(retention);
        if (deleted > 0) log.info("Deleted {} idempotency keys older than {}", deleted, retention);
    }
}
