package vn.edu.sales.infrastructure.persistence.product;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;

class CaffeineProductCacheMetricsTest {
    @Test
    @DisplayName("AC-6 (O-6): the in-memory cache reports hits and misses per region, tagged layer=memory")
    void reportsHitsAndMissesPerRegion() {
        var registry = new SimpleMeterRegistry();
        var cache = new CaffeineProductCache(Duration.ofSeconds(30), Duration.ofSeconds(10), 100);
        cache.bindTo(registry);
        Product product = new Product(1L, "SKU-1", "Tea", "Green", new BigDecimal("10.00"), 5, ProductStatus.ACTIVE, 0L);

        cache.getOrLoadDetail(1L, () -> Optional.of(product));
        cache.getOrLoadDetail(1L, () -> Optional.of(product));

        assertThat(registry.get("cache.gets").tags("cache", "product.details", "result", "hit", "layer", "memory")
                .functionCounter().count()).isEqualTo(1);
        assertThat(registry.get("cache.gets").tags("cache", "product.details", "result", "miss", "layer", "memory")
                .functionCounter().count()).isEqualTo(1);
        assertThat(registry.find("cache.gets").tags("cache", "product.pages", "layer", "memory").meters())
                .isNotEmpty();
    }
}
