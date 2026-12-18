package vn.edu.sales.infrastructure.persistence.product;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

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

    public RedisProductCache(
            StringRedisTemplate redis,
            ObjectMapper objectMapper,
            @Value("${app.product-cache.ttl:30s}") Duration detailTtl,
            @Value("${app.product-cache.page-ttl:10s}") Duration pageTtl) {
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.detailTtl = detailTtl;
        this.pageTtl = pageTtl;
    }

    @Override
    public ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader) {
        String key = null;
        try {
            String gen = redis.opsForValue().get(PAGES_GEN_KEY);
            if (gen == null) {
                redis.opsForValue().setIfAbsent(PAGES_GEN_KEY, "0");
                gen = "0";
            }
            String generation = gen;
            String encodedQuery = Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(normalizedQuery.getBytes(StandardCharsets.UTF_8));
            key = PAGE_KEY_PREFIX + generation + ":" + encodedQuery + ":" + page + ":" + size;
            String cached = redis.opsForValue().get(key);
            if (cached != null) {
                return objectMapper.readValue(cached, ProductPage.class);
            }
        } catch (Exception ex) {
            log.warn("Redis page cache read failed; falling back to DB", ex);
            return loader.get();
        }

        ProductPage loaded = loader.get();
        if (key != null) {
            try {
                redis.opsForValue().set(key, objectMapper.writeValueAsString(loaded), pageTtl);
            } catch (Exception ex) {
                log.warn("Redis page cache write failed", ex);
            }
        }
        return loaded;
    }

    @Override
    public Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader) {
        String key = DETAIL_KEY_PREFIX + id;
        try {
            String cached = redis.opsForValue().get(key);
            if (cached != null) {
                return Optional.of(objectMapper.readValue(cached, Product.class));
            }
        } catch (Exception ex) {
            log.warn("Redis detail cache read failed for id={}; falling back to DB", id, ex);
            return loader.get();
        }

        Optional<Product> loaded = loader.get();
        if (loaded.isPresent()) {
            try {
                redis.opsForValue().set(key, objectMapper.writeValueAsString(loaded.get()), detailTtl);
            } catch (JsonProcessingException | RuntimeException ex) {
                log.warn("Redis detail cache write failed for id={}", id, ex);
            }
        }
        return loaded;
    }

    @Override
    public Optional<Product> getOrLoadCatalogDetail(Long id, Supplier<Optional<Product>> loader) {
        String key;
        try {
            String gen = redis.opsForValue().get(CATALOG_GEN_KEY_PREFIX + id);
            key = CATALOG_DETAIL_KEY_PREFIX + (gen == null ? "0" : gen) + ":" + id;
            String cached = redis.opsForValue().get(key);
            if (cached != null) {
                return Optional.of(objectMapper.readValue(cached, Product.class));
            }
        } catch (Exception ex) {
            log.warn("Redis catalog detail cache read failed for id={}; falling back to DB", id, ex);
            return loader.get();
        }

        Optional<Product> loaded = loader.get();
        if (loaded.isPresent()) {
            try {
                redis.opsForValue().set(key, objectMapper.writeValueAsString(loaded.get()), detailTtl);
            } catch (JsonProcessingException | RuntimeException ex) {
                log.warn("Redis catalog detail cache write failed for id={}", id, ex);
            }
        }
        return loaded;
    }

    @Override
    public void invalidatePages() {
        try {
            redis.opsForValue().increment(PAGES_GEN_KEY);
        } catch (RuntimeException ex) {
            log.warn("Redis page cache invalidation failed", ex);
        }
    }

    @Override
    public void invalidateDetail(Long productId) {
        if (productId == null) return;
        try {
            redis.delete(DETAIL_KEY_PREFIX + productId);
        } catch (RuntimeException ex) {
            log.warn("Redis detail cache invalidation failed for id={}", productId, ex);
        }
        try {
            redis.opsForValue().increment(CATALOG_GEN_KEY_PREFIX + productId);
        } catch (RuntimeException ex) {
            log.warn("Redis catalog detail cache invalidation failed for id={}", productId, ex);
        }
    }
}
