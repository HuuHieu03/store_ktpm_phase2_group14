package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.Product;

import java.util.Optional;

/**
 * Public catalog reads (list, search, detail). Unlike {@link ProductRepository}, an implementation may serve
 * these from a read replica, so results can lag the primary by a bounded amount. Anything that decides on a
 * write (cart, ordering, stock, admin screens) must read through {@link ProductRepository} instead.
 */
public interface ProductCatalog {
    ProductPage searchActive(String normalizedQuery, int page, int size);

    /** The product in any status; callers decide what an INACTIVE product means for them. */
    Optional<Product> findById(Long id);

    /** Catalog reads straight from the repository (the primary database): the behaviour without a replica. */
    static ProductCatalog from(ProductRepository products) {
        return new ProductCatalog() {
            @Override
            public ProductPage searchActive(String normalizedQuery, int page, int size) {
                return products.searchActive(normalizedQuery, page, size);
            }

            @Override
            public Optional<Product> findById(Long id) {
                return products.findById(id);
            }
        };
    }
}
