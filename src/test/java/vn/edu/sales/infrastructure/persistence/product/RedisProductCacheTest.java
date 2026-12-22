package vn.edu.sales.infrastructure.persistence.product;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;
import vn.edu.sales.infrastructure.security.RedisTokenRevocationStore;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class RedisProductCacheTest {
    private StringRedisTemplate redis;
    private ValueOperations<String, String> values;
    private ObjectMapper objectMapper;
    private RedisProductCache cache;

    @SuppressWarnings("unchecked")
    @BeforeEach
    void setUp() {
        redis = mock(StringRedisTemplate.class);
        values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);
        objectMapper = new ObjectMapper();
        cache = new RedisProductCache(redis, objectMapper, Duration.ofSeconds(30), Duration.ofSeconds(10));
    }

    @Test
    // OBS-01, AC-6 (O-6, O-7): hits and misses are counted per cache region, Redis failures as fallbacks.
    void countsHitsMissesAndFallbacks() throws Exception {
        var registry = new SimpleMeterRegistry();
        var metered = new RedisProductCache(redis, objectMapper, Duration.ofSeconds(30), Duration.ofSeconds(10),
                registry);
        Product product = new Product(1L, "SKU-1", "Tea", "Green", new BigDecimal("10.00"), 5, ProductStatus.ACTIVE, 0L);
        when(values.get("product:detail:1")).thenReturn(null, objectMapper.writeValueAsString(product));
        when(values.get("product:detail:2")).thenThrow(new RuntimeException("Redis down"));

        metered.getOrLoadDetail(1L, () -> Optional.of(product));
        metered.getOrLoadDetail(1L, () -> Optional.of(product));
        assertThat(metered.getOrLoadDetail(2L, Optional::empty)).isEmpty();

        assertThat(registry.get("cache.gets").tags("cache", "product.details", "result", "hit", "layer", "redis")
                .counter().count()).isEqualTo(1);
        assertThat(registry.get("cache.gets").tags("cache", "product.details", "result", "miss", "layer", "redis")
                .counter().count()).isEqualTo(1);
        assertThat(registry.get("store.redis.fallback").tags("component", "product_cache", "reason", "error").counter().count())
                .isEqualTo(1);
    }

    @Test
    void cachesDetailOnMissAndReturnsFromRedisOnHit() throws Exception {
        Product product = new Product(1L, "SKU-1", "Tea", "Green", new BigDecimal("10.00"), 5, ProductStatus.ACTIVE, 0L);
        String json = objectMapper.writeValueAsString(product);

        when(values.get("product:detail:1")).thenReturn(null, json);
        AtomicInteger loads = new AtomicInteger();

        Optional<Product> first = cache.getOrLoadDetail(1L, () -> {
            loads.incrementAndGet();
            return Optional.of(product);
        });
        Optional<Product> second = cache.getOrLoadDetail(1L, () -> {
            loads.incrementAndGet();
            return Optional.of(product);
        });

        assertThat(first).contains(product);
        assertThat(second).contains(product);
        assertThat(loads.get()).isEqualTo(1);
        verify(values).set(eq("product:detail:1"), eq(json), eq(Duration.ofSeconds(30)));
    }

    @Test
    void invalidatesDetailAndBumpsPageGeneration() {
        cache.invalidateDetail(5L);
        cache.invalidatePages();

        verify(redis).delete("product:detail:5");
        verify(values).increment("product:pages:gen");
        verify(values).increment("product:catalog-detail:gen:5");
    }

    @Test
    void fallsBackToLoaderWhenRedisThrows() {
        ProductPage expected = new ProductPage(List.of(), 0, 20, 0, 0);
        when(values.get("product:pages:gen")).thenThrow(new RuntimeException("Redis down"));

        ProductPage actual = cache.getOrLoadPage("tea", 0, 20, () -> expected);

        assertThat(actual).isEqualTo(expected);
    }

    @Test
    void sharedCircuitBreakerShortCircuitsRedisWhenOpenAndRecoversAfterHalfOpen() throws Exception {
        AtomicReference<Instant> now = new AtomicReference<>(Instant.parse("2026-12-21T00:00:00Z"));
        Clock clock = new Clock() {
            @Override public ZoneId getZone() { return ZoneId.of("UTC"); }
            @Override public Clock withZone(ZoneId zone) { return this; }
            @Override public Instant instant() { return now.get(); }
        };

        var breaker = new RedisCircuitBreaker(true, 2, Duration.ofSeconds(15), 2, clock);
        var protectedCache = new RedisProductCache(redis, objectMapper, Duration.ofSeconds(30), Duration.ofSeconds(10), breaker);
        var revocationStore = new RedisTokenRevocationStore(redis, 900_000L, breaker);

        Product product = new Product(2L, "SKU-2", "Coffee", "Dark", new BigDecimal("20.00"), 10, ProductStatus.ACTIVE, 0L);
        String json = objectMapper.writeValueAsString(product);

        when(values.get("product:detail:2")).thenThrow(new RuntimeException("Pool exhausted"));

        // 2 failures trip the shared circuit breaker to OPEN
        assertThat(protectedCache.getOrLoadDetail(2L, () -> Optional.of(product))).contains(product);
        assertThat(protectedCache.getOrLoadDetail(2L, () -> Optional.of(product))).contains(product);
        assertThat(breaker.state()).isEqualTo(RedisCircuitBreaker.State.OPEN);
        verify(values, times(2)).get("product:detail:2");

        // Subsequent calls on both cache and token revocation short-circuit without touching Redis
        assertThat(protectedCache.getOrLoadDetail(2L, () -> Optional.of(product))).contains(product);
        assertThat(revocationStore.isRevoked("jti-9", "a@example.test", now.get())).isFalse();
        verify(values, times(2)).get("product:detail:2");
        verify(redis, never()).hasKey(anyString());

        // Advance past openDuration -> HALF_OPEN probes succeed -> CLOSED
        now.updateAndGet(t -> t.plusSeconds(15));
        reset(values);
        when(values.get("product:detail:2")).thenReturn(json);

        assertThat(protectedCache.getOrLoadDetail(2L, Optional::empty)).contains(product);
        assertThat(breaker.state()).isEqualTo(RedisCircuitBreaker.State.HALF_OPEN);
        assertThat(protectedCache.getOrLoadDetail(2L, Optional::empty)).contains(product);
        assertThat(breaker.state()).isEqualTo(RedisCircuitBreaker.State.CLOSED);
    }

    @Test
    void catalogDetailUsesSharedCircuitBreakerAndShortCircuitsWhenOpen() {
        var breaker = new RedisCircuitBreaker(true, 2, Duration.ofSeconds(15), 2, Clock.systemUTC());
        var protectedCache = new RedisProductCache(redis, objectMapper, Duration.ofSeconds(30), Duration.ofSeconds(10), breaker);
        Product product = new Product(3L, "SKU-3", "Oolong", "Light", new BigDecimal("15.00"), 8, ProductStatus.ACTIVE, 0L);

        when(values.get("product:catalog-detail:gen:3")).thenThrow(new RuntimeException("Redis timeout"));

        assertThat(protectedCache.getOrLoadCatalogDetail(3L, () -> Optional.of(product))).contains(product);
        assertThat(protectedCache.getOrLoadCatalogDetail(3L, () -> Optional.of(product))).contains(product);
        assertThat(breaker.state()).isEqualTo(RedisCircuitBreaker.State.OPEN);
        verify(values, times(2)).get("product:catalog-detail:gen:3");

        // Once OPEN, catalog detail reads bypass Redis and go straight to the loader
        assertThat(protectedCache.getOrLoadCatalogDetail(3L, () -> Optional.of(product))).contains(product);
        verify(values, times(2)).get("product:catalog-detail:gen:3");
    }
}
