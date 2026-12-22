package vn.edu.sales.infrastructure.persistence.product;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Metrics;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;
import vn.edu.sales.infrastructure.redis.RedisFallbackCounter;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Base64;
import java.util.Optional;
import java.util.function.Supplier;

@Component
@ConditionalOnProperty(name = "app.redis.enabled", havingValue = "true")
public class RedisProductCache implements ProductCache {
    private static final Logger log = LoggerFactory.getLogger(RedisProductCache.class);
    private static final String PAGES_GEN_KEY = "product:pages:gen";
    private static final String PAGE_KEY_PREFIX = "product:page:";
    private static final String DETAIL_KEY_PREFIX = "product:detail:";
    // Catalog details carry a per-product generation, like pages: a load that started before an
    // invalidation writes under the old generation, where nobody reads it any more.
    private static final String CATALOG_GEN_KEY_PREFIX = "product:catalog-detail:gen:";
    private static final String CATALOG_DETAIL_KEY_PREFIX = "product:catalog-detail:";

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final Duration detailTtl;
    private final Duration pageTtl;
    private final RedisCircuitBreaker circuitBreaker;
    private final Counter pageHits;
    private final Counter pageMisses;
    private final Counter detailHits;
    private final Counter detailMisses;
    private final Counter catalogDetailHits;
    private final Counter catalogDetailMisses;
    /** Redis failed or the circuit breaker skipped it, and the database answered instead (OBS-01, O-7). */
    private final RedisFallbackCounter fallbacks;

    public RedisProductCache(
            StringRedisTemplate redis,
            ObjectMapper objectMapper,
            Duration detailTtl,
            Duration pageTtl) {
        this(redis, objectMapper, detailTtl, pageTtl, new RedisCircuitBreaker(), Metrics.globalRegistry);
    }

    public RedisProductCache(StringRedisTemplate redis, ObjectMapper objectMapper, Duration detailTtl,
                             Duration pageTtl, RedisCircuitBreaker circuitBreaker) {
        this(redis, objectMapper, detailTtl, pageTtl, circuitBreaker, Metrics.globalRegistry);
    }

    public RedisProductCache(StringRedisTemplate redis, ObjectMapper objectMapper, Duration detailTtl,
                             Duration pageTtl, MeterRegistry registry) {
        this(redis, objectMapper, detailTtl, pageTtl, new RedisCircuitBreaker(), registry);
    }

    @Autowired
    public RedisProductCache(
            StringRedisTemplate redis,
            ObjectMapper objectMapper,
            @Value("${app.product-cache.ttl:30s}") Duration detailTtl,
            @Value("${app.product-cache.page-ttl:10s}") Duration pageTtl,
            RedisCircuitBreaker circuitBreaker,
            MeterRegistry registry) {
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.detailTtl = detailTtl;
        this.pageTtl = pageTtl;
        this.circuitBreaker = circuitBreaker != null ? circuitBreaker : new RedisCircuitBreaker();
        // Same names and tags as Micrometer's Caffeine binder, plus layer: one dashboard for both caches (O-6).
        this.pageHits = gets(registry, "product.pages", "hit");
        this.pageMisses = gets(registry, "product.pages", "miss");
        this.detailHits = gets(registry, "product.details", "hit");
        this.detailMisses = gets(registry, "product.details", "miss");
        this.catalogDetailHits = gets(registry, "product.catalog_details", "hit");
        this.catalogDetailMisses = gets(registry, "product.catalog_details", "miss");
        this.fallbacks = new RedisFallbackCounter(registry, "product_cache");
    }

    private static Counter gets(MeterRegistry registry, String cache, String result) {
        return Counter.builder("cache.gets")
                .description("Cache lookups by result")
                .tags("cache", cache, "result", result, "layer", "redis")
                .register(registry);
    }

    /** Asks the breaker before calling Redis; when it is open the skipped call counts as a fallback. */
    private boolean redisAllowed() {
        if (circuitBreaker.allowRequest()) {
            return true;
        }
        fallbacks.circuitOpen();
        return false;
    }

    @Override
    public ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader) {
        if (!redisAllowed()) {
            return loader.get();
        }
        String key;
        String cached;
        try {
            String gen = redis.opsForValue().get(PAGES_GEN_KEY);
            if (gen == null) {
                redis.opsForValue().setIfAbsent(PAGES_GEN_KEY, "0");
                gen = "0";
            }
            String encodedQuery = Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(normalizedQuery.getBytes(StandardCharsets.UTF_8));
            key = PAGE_KEY_PREFIX + gen + ":" + encodedQuery + ":" + page + ":" + size;
            cached = redis.opsForValue().get(key);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis page cache read failed; falling back to DB", ex);
            return loader.get();
        }

        if (cached != null) {
            try {
                ProductPage hit = objectMapper.readValue(cached, ProductPage.class);
                pageHits.increment();
                return hit;
            } catch (JsonProcessingException ex) {
                log.warn("Redis page cache deserialization failed; falling back to DB", ex);
                pageMisses.increment();
                return loader.get();
            }
        }

        pageMisses.increment();
        ProductPage loaded = loader.get();
        if (key != null) {
            String serialized;
            try {
                serialized = objectMapper.writeValueAsString(loaded);
            } catch (JsonProcessingException ex) {
                log.warn("Redis page cache serialization failed", ex);
                return loaded;
            }
            if (redisAllowed()) {
                try {
                    redis.opsForValue().set(key, serialized, pageTtl);
                    circuitBreaker.recordSuccess();
                } catch (RuntimeException ex) {
                    circuitBreaker.recordFailure(ex);
                    fallbacks.error();
                    log.warn("Redis page cache write failed", ex);
                }
            }
        }
        return loaded;
    }

    @Override
    public Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader) {
        if (!redisAllowed()) {
            return loader.get();
        }
        String key = DETAIL_KEY_PREFIX + id;
        String cached;
        try {
            cached = redis.opsForValue().get(key);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis detail cache read failed for id={}; falling back to DB", id, ex);
            return loader.get();
        }

        if (cached != null) {
            try {
                Optional<Product> hit = Optional.of(objectMapper.readValue(cached, Product.class));
                detailHits.increment();
                return hit;
            } catch (JsonProcessingException ex) {
                log.warn("Redis detail cache deserialization failed for id={}; falling back to DB", id, ex);
                detailMisses.increment();
                return loader.get();
            }
        }

        detailMisses.increment();
        Optional<Product> loaded = loader.get();
        if (loaded.isPresent()) {
            String serialized;
            try {
                serialized = objectMapper.writeValueAsString(loaded.get());
            } catch (JsonProcessingException ex) {
                log.warn("Redis detail cache serialization failed for id={}", id, ex);
                return loaded;
            }
            if (redisAllowed()) {
                try {
                    redis.opsForValue().set(key, serialized, detailTtl);
                    circuitBreaker.recordSuccess();
                } catch (RuntimeException ex) {
                    circuitBreaker.recordFailure(ex);
                    fallbacks.error();
                    log.warn("Redis detail cache write failed for id={}", id, ex);
                }
            }
        }
        return loaded;
    }

    @Override
    public Optional<Product> getOrLoadCatalogDetail(Long id, Supplier<Optional<Product>> loader) {
        if (!redisAllowed()) {
            return loader.get();
        }
        String key;
        String cached;
        try {
            String gen = redis.opsForValue().get(CATALOG_GEN_KEY_PREFIX + id);
            key = CATALOG_DETAIL_KEY_PREFIX + (gen == null ? "0" : gen) + ":" + id;
            cached = redis.opsForValue().get(key);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis catalog detail cache read failed for id={}; falling back to DB", id, ex);
            return loader.get();
        }

        if (cached != null) {
            try {
                Optional<Product> hit = Optional.of(objectMapper.readValue(cached, Product.class));
                catalogDetailHits.increment();
                return hit;
            } catch (JsonProcessingException ex) {
                log.warn("Redis catalog detail cache deserialization failed for id={}; falling back to DB", id, ex);
                catalogDetailMisses.increment();
                return loader.get();
            }
        }

        catalogDetailMisses.increment();
        Optional<Product> loaded = loader.get();
        if (loaded.isPresent()) {
            String serialized;
            try {
                serialized = objectMapper.writeValueAsString(loaded.get());
            } catch (JsonProcessingException ex) {
                log.warn("Redis catalog detail cache serialization failed for id={}", id, ex);
                return loaded;
            }
            if (redisAllowed()) {
                try {
                    redis.opsForValue().set(key, serialized, detailTtl);
                    circuitBreaker.recordSuccess();
                } catch (RuntimeException ex) {
                    circuitBreaker.recordFailure(ex);
                    fallbacks.error();
                    log.warn("Redis catalog detail cache write failed for id={}", id, ex);
                }
            }
        }
        return loaded;
    }

    @Override
    public void invalidatePages() {
        if (!redisAllowed()) {
            return;
        }
        try {
            redis.opsForValue().increment(PAGES_GEN_KEY);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis page cache invalidation failed", ex);
        }
    }

    @Override
    public void invalidateDetail(Long productId) {
        if (productId == null || !redisAllowed()) {
            return;
        }
        try {
            redis.delete(DETAIL_KEY_PREFIX + productId);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis detail cache invalidation failed for id={}", productId, ex);
        }
        if (!redisAllowed()) {
            return;
        }
        try {
            redis.opsForValue().increment(CATALOG_GEN_KEY_PREFIX + productId);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis catalog detail cache invalidation failed for id={}", productId, ex);
        }
    }
}
