package vn.edu.sales.infrastructure.persistence.product;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import io.micrometer.core.instrument.binder.cache.CaffeineCacheMetrics;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import vn.edu.sales.domain.model.FlashSale;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.function.Supplier;

/**
 * The public Flash Sale list, which every open page asks for every 15 seconds, kept for a few seconds in memory.
 * For display only: cart and checkout read the price and the units left from the database.
 * <p>
 * Each backend has its own copy. A sale created or stopped here shows at once here and within the TTL on the other
 * backend; units sold may lag by the TTL as well.
 */
@Component
class FlashSaleListCache implements MeterBinder {
    private static final String KEY = "public";
    private final Cache<String, List<FlashSale>> lists;

    FlashSaleListCache(@Value("${app.flash-sale.list-ttl:5s}") Duration ttl) {
        this.lists = Caffeine.newBuilder().expireAfterWrite(ttl).maximumSize(1).recordStats().build();
    }

    /** Requests that find the list expired wait for one database read instead of each doing their own. */
    List<FlashSale> get(Instant now, Supplier<List<FlashSale>> loader) {
        return lists.get(KEY, ignored -> loader.get()).stream().filter(sale -> sale.endsAt().isAfter(now)).toList();
    }

    /** After the commit: before it, another request would read the old list and keep it. */
    void changed() {
        if (!TransactionSynchronizationManager.isSynchronizationActive()) {
            lists.invalidateAll();
            return;
        }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCommit() {
                lists.invalidateAll();
            }
        });
    }

    @Override
    public void bindTo(MeterRegistry registry) {
        CaffeineCacheMetrics.monitor(registry, lists, "flash.sales", "layer", "memory");
    }
}
