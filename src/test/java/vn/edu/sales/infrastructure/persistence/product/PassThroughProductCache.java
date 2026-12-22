package vn.edu.sales.infrastructure.persistence.product;

import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

import java.util.Optional;
import java.util.function.Supplier;

/** A cache that never caches, so every catalog read reaches the database. */
class PassThroughProductCache implements ProductCache {
    @Override
    public ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader) {
        return loader.get();
    }

    @Override
    public Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader) {
        return loader.get();
    }

    @Override
    public Optional<Product> getOrLoadCatalogDetail(Long id, Supplier<Optional<Product>> loader) {
        return loader.get();
    }

    @Override
    public void invalidatePages() {
    }

    @Override
    public void invalidateDetail(Long productId) {
    }
}
