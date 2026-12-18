package vn.edu.sales.infrastructure.persistence.product;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;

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
}
