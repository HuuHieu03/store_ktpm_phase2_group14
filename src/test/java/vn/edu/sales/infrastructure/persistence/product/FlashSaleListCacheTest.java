package vn.edu.sales.infrastructure.persistence.product;

import org.junit.jupiter.api.Test;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import vn.edu.sales.domain.model.FlashSale;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

class FlashSaleListCacheTest {
    private static final Instant NOW = Instant.parse("2026-12-23T10:00:00Z");
    private final AtomicInteger reads = new AtomicInteger();

    private static FlashSale sale(Instant endsAt) {
        return new FlashSale(1L, 1L, "S", "Sale", BigDecimal.TEN, 5, BigDecimal.ONE, NOW.minusSeconds(60), endsAt,
                5, 0, false, true);
    }

    private List<FlashSale> read(FlashSaleListCache cache, Instant now) {
        return cache.get(now, () -> {
            reads.incrementAndGet();
            return List.of(sale(NOW.plusSeconds(3)));
        });
    }

    @Test
    void readsTheDatabaseOnceUntilTheListChanges() {
        var cache = new FlashSaleListCache(Duration.ofMinutes(1));
        read(cache, NOW);
        read(cache, NOW);
        assertThat(reads).hasValue(1);
        cache.changed();
        read(cache, NOW);
        assertThat(reads).hasValue(2);
    }

    @Test
    void aSaleThatEndsLeavesTheListOnTimeEvenWhileCached() {
        var cache = new FlashSaleListCache(Duration.ofMinutes(1));
        assertThat(read(cache, NOW)).hasSize(1);
        assertThat(read(cache, NOW.plusSeconds(3))).isEmpty();
        assertThat(reads).hasValue(1);
    }

    @Test
    void insideATransactionTheListIsDroppedAfterTheCommitOnly() {
        var cache = new FlashSaleListCache(Duration.ofMinutes(1));
        read(cache, NOW);
        TransactionSynchronizationManager.initSynchronization();
        try {
            cache.changed();
            read(cache, NOW);
            assertThat(reads).hasValue(1);
            TransactionSynchronizationManager.getSynchronizations().forEach(TransactionSynchronization::afterCommit);
        } finally {
            TransactionSynchronizationManager.clearSynchronization();
        }
        read(cache, NOW);
        assertThat(reads).hasValue(2);
    }

    @Test
    void manyPagesAtOnceCauseOneRead() throws Exception {
        var cache = new FlashSaleListCache(Duration.ofMinutes(1));
        var start = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(20)) {
            for (int i = 0; i < 20; i++) {
                pool.submit(() -> {
                    start.await();
                    return cache.get(NOW, () -> {
                        reads.incrementAndGet();
                        try {
                            Thread.sleep(50);
                        } catch (InterruptedException interrupted) {
                            Thread.currentThread().interrupt();
                        }
                        return List.of();
                    });
                });
            }
            start.countDown();
        }
        assertThat(reads).hasValue(1);
    }
}
