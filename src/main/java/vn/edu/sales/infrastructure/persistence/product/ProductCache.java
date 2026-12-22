package vn.edu.sales.infrastructure.persistence.product;

import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

import java.util.Optional;
import java.util.function.Supplier;

public interface ProductCache {
    ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader);

    Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader);

    /**
     * Detail for the public catalog, kept apart from {@link #getOrLoadDetail}: it may be loaded from a read
     * replica, and internal readers (admin, soft delete) must never be handed replica data.
     * {@link #invalidateDetail} clears both.
     */
    Optional<Product> getOrLoadCatalogDetail(Long id, Supplier<Optional<Product>> loader);

    void invalidatePages();

    /** Clears the product's detail in both the internal and the catalog area. */
    void invalidateDetail(Long productId);
}
