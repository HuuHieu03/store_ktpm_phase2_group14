package vn.edu.sales.infrastructure.persistence.product;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import com.github.benmanes.caffeine.cache.stats.CacheStats;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import io.micrometer.core.instrument.binder.cache.CaffeineCacheMetrics;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

import java.time.Duration;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;

@Component
@ConditionalOnProperty(name = "app.redis.enabled", havingValue = "false", matchIfMissing = true)
public class CaffeineProductCache implements ProductCache, MeterBinder {
    private final Cache<PageKey, ProductPage> pages;
    private final Cache<DetailKey, Product> details;
    private final Cache<DetailKey, Product> catalogDetails;
    private final AtomicLong pageGeneration = new AtomicLong();
    private final ConcurrentMap<Long, AtomicLong> detailGenerations = new ConcurrentHashMap<>();

    public CaffeineProductCache(
            @Value("${app.product-cache.ttl:30s}") Duration ttl,
            @Value("${app.product-cache.page-ttl:10s}") Duration pageTtl,
            @Value("${app.product-cache.maximum-size:1000}") long maximumSize) {
        this.pages = Caffeine.newBuilder().expireAfterWrite(pageTtl).maximumSize(maximumSize).recordStats().build();
        this.details = Caffeine.newBuilder().expireAfterWrite(ttl).maximumSize(maximumSize).recordStats().build();
        this.catalogDetails = Caffeine.newBuilder().expireAfterWrite(ttl).maximumSize(maximumSize).build();
    }

    @Override
    public ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader) {
        PageKey key = new PageKey(pageGeneration.get(), normalizedQuery, page, size);
        return pages.get(key, ignored -> loader.get());
    }

    @Override
    public Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader) {
        long gen = detailGeneration(id);
        return Optional.ofNullable(details.get(new DetailKey(gen, id),
                ignored -> loader.get().orElse(null)));
    }

    @Override
    public Optional<Product> getOrLoadCatalogDetail(Long id, Supplier<Optional<Product>> loader) {
        long gen = detailGeneration(id);
        return Optional.ofNullable(catalogDetails.get(new DetailKey(gen, id),
                ignored -> loader.get().orElse(null)));
    }

    @Override
    public void invalidatePages() {
        pageGeneration.incrementAndGet();
        pages.invalidateAll();
    }

    @Override
    public void invalidateDetail(Long productId) {
        if (productId == null) return;
        long newGen = detailGenerations.computeIfAbsent(productId, ignored -> new AtomicLong()).incrementAndGet();
        details.invalidate(new DetailKey(newGen - 1, productId));
        catalogDetails.invalidate(new DetailKey(newGen - 1, productId));
    }

    /** Hit/miss per region for monitoring (OBS-01, O-6); same names and tags as the Redis cache. */
    @Override
    public void bindTo(MeterRegistry registry) {
        CaffeineCacheMetrics.monitor(registry, pages, "product.pages", "layer", "memory");
        CaffeineCacheMetrics.monitor(registry, details, "product.details", "layer", "memory");
    }

    public CacheStats pagesStats() {
        return pages.stats();
    }

    public CacheStats detailsStats() {
        return details.stats();
    }

    private long detailGeneration(Long productId) {
        AtomicLong gen = detailGenerations.get(productId);
        return gen == null ? 0L : gen.get();
    }

    private record PageKey(long generation, String query, int page, int size) {}
    private record DetailKey(long generation, Long id) {}
}
