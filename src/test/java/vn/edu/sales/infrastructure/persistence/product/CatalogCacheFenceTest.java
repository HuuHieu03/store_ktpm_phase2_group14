package vn.edu.sales.infrastructure.persistence.product;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;

import static org.assertj.core.api.Assertions.assertThat;

/** Spec L9 AC-6: a stale catalog entry loaded from a lagging replica right after a write does not survive. */
class CatalogCacheFenceTest {
    private static final Duration DELAY = Duration.ofMillis(150);
    private final ScheduledExecutorService scheduler = Executors.newSingleThreadScheduledExecutor();

    @AfterEach
    void stop() {
        scheduler.shutdownNow();
    }

    private static Product product(String price) {
        return new Product(7L, "KB-7", "Keyboard", "", new BigDecimal(price), 3, ProductStatus.ACTIVE, 1L);
    }

    @Test
    void staleEntryLoadedAfterTheWriteDisappearsAfterTheDelay() throws InterruptedException {
        var cache = new CaffeineProductCache(Duration.ofSeconds(30), Duration.ofSeconds(10), 100);
        var fence = new CatalogCacheFence(cache, DELAY, scheduler, System::nanoTime);
        cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("100")));

        // Admin changes the price: first invalidation at commit, then the fence.
        cache.invalidateDetail(7L);
        fence.invalidatedAfterCommit(List.of(7L), false);
        // A read right after the write hits a replica that has not applied it yet.
        cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("100")));
        assertThat(cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("120")))).map(Product::price)
                .contains(new BigDecimal("100"));

        Thread.sleep(DELAY.toMillis() + 150);

        assertThat(cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("120")))).map(Product::price)
                .contains(new BigDecimal("120"));
    }

    @Test
    void repeatedWritesMergeIntoOneRepeatAtLeastTheDelayAfterTheLastWrite() throws InterruptedException {
        List<Long> invalidatedAt = new CopyOnWriteArrayList<>();
        List<String> pages = new CopyOnWriteArrayList<>();
        ProductCache recording = new PassThroughProductCache() {
            @Override
            public void invalidateDetail(Long productId) {
                invalidatedAt.add(System.nanoTime());
            }

            @Override
            public void invalidatePages() {
                pages.add("pages");
            }
        };
        var fence = new CatalogCacheFence(recording, DELAY, scheduler, System::nanoTime);

        fence.invalidatedAfterCommit(List.of(7L), true);
        Thread.sleep(100);
        long lastWrite = System.nanoTime();
        fence.invalidatedAfterCommit(List.of(7L), false);
        Thread.sleep(DELAY.toMillis() + 250);

        assertThat(invalidatedAt).hasSize(1);
        assertThat(invalidatedAt.get(0) - lastWrite).isGreaterThanOrEqualTo(DELAY.toNanos());
        assertThat(pages).hasSize(1);
    }

    @Test
    void catalogAndInternalDetailsAreSeparateButClearedTogether() {
        var cache = new CaffeineProductCache(Duration.ofSeconds(30), Duration.ofSeconds(10), 100);
        cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("90")));   // e.g. from the replica

        assertThat(cache.getOrLoadDetail(7L, () -> Optional.of(product("100")))).map(Product::price)
                .contains(new BigDecimal("100"));

        cache.invalidateDetail(7L);
        assertThat(cache.getOrLoadCatalogDetail(7L, () -> Optional.of(product("120")))).map(Product::price)
                .contains(new BigDecimal("120"));
        assertThat(cache.getOrLoadDetail(7L, () -> Optional.of(product("120")))).map(Product::price)
                .contains(new BigDecimal("120"));
    }
}
