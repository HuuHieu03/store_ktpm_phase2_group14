package vn.edu.sales.infrastructure.persistence.product;

import com.github.benmanes.caffeine.cache.stats.CacheStats;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.OptionalInt;

@Repository
public class ProductRepositoryAdapter implements ProductRepository {
    private final SpringDataProductRepository repository;
    private final ProductCache cache;
    private CatalogCacheFence fence;

    public ProductRepositoryAdapter(SpringDataProductRepository repository,
                                    Duration ttl,
                                    long maximumSize) {
        this(repository, ttl, Duration.ofSeconds(10), maximumSize);
    }

    public ProductRepositoryAdapter(SpringDataProductRepository repository,
                                    Duration ttl,
                                    Duration pageTtl,
                                    long maximumSize) {
        this(repository, new CaffeineProductCache(ttl, pageTtl, maximumSize));
    }

    @Autowired
    public ProductRepositoryAdapter(SpringDataProductRepository repository, ProductCache cache) {
        this.repository = repository;
        this.cache = cache;
    }

    /** Only present with app.read-replica.enabled=true: repeats each invalidation once the replica caught up. */
    @Autowired(required = false)
    public void setCatalogCacheFence(CatalogCacheFence fence) {
        this.fence = fence;
    }

    private void fenceAfterCommit(List<Long> productIds, boolean pages) {
        if (fence != null) fence.invalidatedAfterCommit(productIds, pages);
    }

    public CacheStats pagesStats() {
        return cache instanceof CaffeineProductCache caffeine ? caffeine.pagesStats() : CacheStats.empty();
    }

    public CacheStats detailsStats() {
        return cache instanceof CaffeineProductCache caffeine ? caffeine.detailsStats() : CacheStats.empty();
    }

    @Override
    public Product save(Product product) {
        ProductJpaEntity entity = new ProductJpaEntity(
                product.id(), product.sku(), product.name(), product.description(), product.price(),
                product.stockQuantity(), product.status(), product.version()
        );
        Product saved = toDomain(repository.saveAndFlush(entity));
        runAfterCommit(() -> {
            cache.invalidatePages();
            cache.invalidateDetail(saved.id());
            fenceAfterCommit(List.of(saved.id()), true);
        });
        return saved;
    }

    @Override
    public List<Product> findAllActive() {
        return repository.findAllByStatusOrderByIdDesc(ProductStatus.ACTIVE).stream()
                .map(this::toDomain)
                .toList();
    }

    @Override
    public ProductPage searchActive(String query, int page, int size) {
        String normalized = query == null ? "" : query.trim();
        if (!TransactionSynchronizationManager.isActualTransactionActive()) {
            return cache.getOrLoadPage(normalized, page, size, () -> loadPage(normalized, page, size));
        }
        return loadPage(normalized, page, size);
    }

    private ProductPage loadPage(String normalized, int page, int size) {
        var result = repository.searchByStatus(ProductStatus.ACTIVE, normalized, PageRequest.of(page, size));
        return new ProductPage(result.getContent().stream().map(this::toDomain).toList(),
                page, size, result.getTotalElements(), result.getTotalPages());
    }

    @Override
    public Optional<Product> findById(Long id) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()) {
            return cache.getOrLoadDetail(id, () -> repository.findById(id).map(this::toDomain));
        }
        return repository.findById(id).map(this::toDomain);
    }

    @Override
    public List<Product> findAllByIds(List<Long> ids) {
        return repository.findAllById(ids).stream().map(this::toDomain).toList();
    }

    @Override
    public List<Product> findAllByIdsForUpdate(List<Long> ids) {
        return repository.findAllByIdsForUpdate(ids).stream().map(this::toDomain).toList();
    }

    @Override
    public OptionalInt decreaseStock(Long productId, int quantity) {
        int updatedRows = repository.decreaseStock(productId, quantity);
        if (updatedRows == 0) return OptionalInt.empty();
        // Same transaction, so this reads our own update even while other buyers wait on the row.
        int remaining = repository.stockQuantityOf(productId);
        boolean depleted = remaining == 0;
        runAfterCommit(() -> {
            cache.invalidateDetail(productId);
            if (depleted) {
                cache.invalidatePages();
            }
            fenceAfterCommit(List.of(productId), depleted);
        });
        return OptionalInt.of(remaining);
    }

    @Override
    public OptionalInt increaseStock(Long productId, int quantity) {
        int updatedRows = repository.increaseStock(productId, quantity);
        if (updatedRows == 0) return OptionalInt.empty();
        // Same transaction, so this reads our own update even while other buyers wait on the row.
        int remaining = repository.stockQuantityOf(productId);
        boolean restockedFromZero = quantity > 0 && remaining == quantity;
        runAfterCommit(() -> {
            cache.invalidateDetail(productId);
            if (restockedFromZero) {
                cache.invalidatePages();
            }
            fenceAfterCommit(List.of(productId), restockedFromZero);
        });
        return OptionalInt.of(remaining);
    }

    @Override
    public List<Product> saveAll(List<Product> products) {
        List<ProductJpaEntity> entities = products.stream().map(product -> new ProductJpaEntity(
                product.id(), product.sku(), product.name(), product.description(), product.price(),
                product.stockQuantity(), product.status(), product.version())).toList();
        List<Product> saved = repository.saveAll(entities).stream().map(this::toDomain).toList();
        List<Long> savedIds = saved.stream().map(Product::id).toList();
        runAfterCommit(() -> {
            cache.invalidatePages();
            savedIds.forEach(cache::invalidateDetail);
            fenceAfterCommit(savedIds, true);
        });
        return saved;
    }

    @Override
    public boolean existsBySku(String sku) {
        return repository.existsBySku(sku);
    }

    private Product toDomain(ProductJpaEntity entity) {
        return new Product(
                entity.getId(), entity.getSku(), entity.getName(), entity.getDescription(), entity.getPrice(),
                entity.getStockQuantity(), entity.getStatus(), entity.getVersion()
        );
    }

    private void runAfterCommit(Runnable action) {
        if (TransactionSynchronizationManager.isActualTransactionActive()
                && TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override public void afterCommit() { action.run(); }
            });
        } else {
            action.run();
        }
    }
}
