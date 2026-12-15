package vn.edu.sales.infrastructure.persistence.replica;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import vn.edu.sales.application.port.out.ProductCatalog;
import vn.edu.sales.infrastructure.persistence.product.CatalogCacheFence;
import vn.edu.sales.infrastructure.persistence.product.ProductCache;
import vn.edu.sales.infrastructure.persistence.product.ReplicaRoutingProductCatalog;

import java.time.Duration;
import java.util.concurrent.Executors;

/**
 * Read replica for public catalog reads (spec L9, part 2). Off by default; with it off, every read goes to the
 * primary exactly as before. Everything else (cart, orders, stock, accounts, admin) always uses the primary.
 */
@Configuration
@ConditionalOnProperty(name = "app.read-replica.enabled", havingValue = "true")
public class ReadReplicaConfig {
    /** Spec L9: catalog data may lag the primary by at most this much. */
    static final Duration MAX_STALENESS = Duration.ofSeconds(1);

    /**
     * The replica is used only while it is at most {@code maxLag} behind, and the cache is invalidated again
     * {@code fenceDelay} after each write; stale data is visible for at most about {@code fenceDelay}.
     */
    static void validate(String url, Duration maxLag, Duration fenceDelay) {
        if (url == null || url.isBlank()) {
            throw new IllegalStateException("app.read-replica.enabled=true needs app.read-replica.url (READ_REPLICA_URL)");
        }
        if (maxLag.isNegative() || maxLag.compareTo(fenceDelay) >= 0 || fenceDelay.compareTo(MAX_STALENESS) >= 0) {
            throw new IllegalStateException("Read replica needs max-lag < fence-delay < " + MAX_STALENESS.toMillis()
                    + " ms, got max-lag=" + maxLag.toMillis() + " ms, fence-delay=" + fenceDelay.toMillis() + " ms");
        }
    }

    @Bean(destroyMethod = "close")
    ReadReplicaConnections readReplicaConnections(
            @Value("${spring.datasource.url}") String primaryUrl,
            @Value("${spring.datasource.username:}") String username,
            @Value("${spring.datasource.password:}") String password,
            @Value("${app.read-replica.url:}") String replicaUrl,
            @Value("${app.read-replica.max-lag:500ms}") Duration maxLag,
            @Value("${app.read-replica.fence-delay:750ms}") Duration fenceDelay,
            @Value("${app.read-replica.connect-timeout:250ms}") Duration connectTimeout,
            @Value("${app.read-replica.query-timeout:10s}") Duration queryTimeout,
            @Value("${app.read-replica.pool-size:10}") int poolSize) {
        validate(replicaUrl, maxLag, fenceDelay);
        return new ReadReplicaConnections(primaryUrl, replicaUrl, username, password, connectTimeout, queryTimeout,
                poolSize);
    }

    @Bean
    ReplicaFreshness replicaFreshness(ReadReplicaConnections connections,
                                      @Value("${app.read-replica.max-lag:500ms}") Duration maxLag,
                                      @Value("${app.read-replica.probe-interval:200ms}") Duration probeInterval) {
        ReplicaFreshness freshness = new ReplicaFreshness(connections, maxLag, System::currentTimeMillis);
        connections.startProbing(freshness, probeInterval);
        return freshness;
    }

    @Bean
    ProductCatalog replicaRoutingProductCatalog(ReadReplicaConnections connections, ReplicaFreshness freshness,
                                                ProductCache cache) {
        return new ReplicaRoutingProductCatalog(connections.primaryJdbc(), connections.replicaJdbc(),
                () -> freshness.preferredSource() == ReplicaFreshness.Source.REPLICA, cache);
    }

    @Bean(destroyMethod = "close")
    CatalogCacheFence catalogCacheFence(ProductCache cache,
                                        @Value("${app.read-replica.fence-delay:750ms}") Duration fenceDelay) {
        return new CatalogCacheFence(cache, fenceDelay, Executors.newSingleThreadScheduledExecutor(runnable -> {
            Thread thread = new Thread(runnable, "catalog-cache-fence");
            thread.setDaemon(true);
            return thread;
        }), System::nanoTime);
    }
}
