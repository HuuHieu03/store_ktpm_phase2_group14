package vn.edu.sales.infrastructure.persistence.product;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.time.Duration;
import java.util.Collection;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;

/**
 * Delayed second invalidation of the catalog cache (spec L9, AC-6).
 *
 * <p>Right after a product write commits, its cache entries are invalidated. A catalog read that misses the
 * cache in the next moments may still be served by a replica that has not applied the write yet, and would
 * put the old value back in the cache for a full TTL. So every invalidation is repeated {@code delay} later.
 * The replica is only used while it is at most {@code maxLag} behind ({@code ReplicaFreshness}), and
 * {@code maxLag < delay}: any entry still readable after the repeat was loaded at least {@code delay} after
 * the write, from a server that already had it. Stale catalog data is therefore visible for at most
 * about {@code delay}.
 *
 * <p>Repeats for the same key are merged; the repeat always happens at least {@code delay} after the last write.
 */
public class CatalogCacheFence implements AutoCloseable {
    private static final Logger log = LoggerFactory.getLogger(CatalogCacheFence.class);
    private static final Object PAGES = new Object();

    private final ProductCache cache;
    private final long delayNanos;
    private final ScheduledExecutorService scheduler;
    private final LongSupplier nanoClock;
    private final ConcurrentMap<Object, Long> deadlines = new ConcurrentHashMap<>();

    public CatalogCacheFence(ProductCache cache, Duration delay, ScheduledExecutorService scheduler,
                             LongSupplier nanoClock) {
        this.cache = cache;
        this.delayNanos = delay.toNanos();
        this.scheduler = scheduler;
        this.nanoClock = nanoClock;
    }

    /** Called after the first invalidation of these products (and of the pages, if {@code pages}). */
    public void invalidatedAfterCommit(Collection<Long> productIds, boolean pages) {
        productIds.forEach(this::schedule);
        if (pages) schedule(PAGES);
    }

    private void schedule(Object key) {
        long deadline = nanoClock.getAsLong() + delayNanos;
        boolean[] added = {false};
        deadlines.compute(key, (ignored, previous) -> {
            added[0] = previous == null;
            return previous == null ? deadline : Math.max(previous, deadline);
        });
        if (added[0]) scheduler.schedule(() -> fire(key), delayNanos, TimeUnit.NANOSECONDS);
    }

    private void fire(Object key) {
        long now = nanoClock.getAsLong();
        Long remaining = deadlines.compute(key, (ignored, deadline) -> deadline == null || now >= deadline ? null : deadline);
        if (remaining != null) {
            scheduler.schedule(() -> fire(key), remaining - now, TimeUnit.NANOSECONDS);
            return;
        }
        try {
            if (key == PAGES) cache.invalidatePages();
            else cache.invalidateDetail((Long) key);
        } catch (RuntimeException ex) {
            log.warn("Delayed catalog cache invalidation failed for {}", key == PAGES ? "pages" : key, ex);
        }
    }

    @Override
    public void close() {
        scheduler.shutdownNow();
    }
}
