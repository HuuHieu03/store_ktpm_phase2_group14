package vn.edu.sales.infrastructure.persistence.product;

import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

import java.util.Optional;
import java.util.function.Supplier;

public interface ProductCache {
    ProductPage getOrLoadPage(String normalizedQuery, int page, int size, Supplier<ProductPage> loader);

    Optional<Product> getOrLoadDetail(Long id, Supplier<Optional<Product>> loader);

    void invalidatePages();

    void invalidateDetail(Long productId);
}
