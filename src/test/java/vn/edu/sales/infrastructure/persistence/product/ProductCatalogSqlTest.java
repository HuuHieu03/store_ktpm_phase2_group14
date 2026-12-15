package vn.edu.sales.infrastructure.persistence.product;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Spec L9 AC-8: the plain SQL of {@link ReplicaRoutingProductCatalog} returns exactly what the JPA queries
 * behind {@link ProductRepositoryAdapter} return, so turning the replica on does not change any result.
 */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:l9-catalog-sql;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "spring.jpa.hibernate.ddl-auto=create-drop",
        "app.seed.enabled=false"
})
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class ProductCatalogSqlTest {
    @Autowired
    private SpringDataProductRepository springData;

    @Autowired
    private JdbcTemplate jdbc;

    private ProductRepositoryAdapter jpa;
    private ReplicaRoutingProductCatalog sql;

    @BeforeEach
    void products() {
        for (String table : List.of("inventory_movements", "cart_items", "order_items", "orders", "products")) {
            jdbc.update("DELETE FROM " + table);
        }
        jpa = new ProductRepositoryAdapter(springData, new PassThroughProductCache());
        sql = new ReplicaRoutingProductCatalog(jdbc, jdbc, () -> true, new PassThroughProductCache());
        String[][] rows = {
                {"KB-001", "Bàn phím cơ", "ACTIVE"}, {"KB-002", "Keyboard Logitech", "ACTIVE"},
                {"MS-001", "Chuột không dây", "ACTIVE"}, {"MS-002", "Mouse pad", "INACTIVE"},
                {"HD-001", "Tai nghe", "ACTIVE"}, {"KB-003", "Bàn phím cũ", "INACTIVE"},
                {"LT-001", "Laptop 100% mới", "ACTIVE"}, {"LT-002", "Laptop_gaming", "ACTIVE"}};
        for (String[] row : rows) {
            jpa.save(new Product(null, row[0], row[1], "mô tả", new BigDecimal("1000.50"), 7,
                    ProductStatus.valueOf(row[2]), null));
        }
    }

    @Test
    void searchMatchesTheJpaQuery() {
        for (String query : List.of("", "kb", "KB-00", "bàn", "BÀN PHÍM", "keyboard", "mouse", "%", "_", "100%",
                "không-có", "laptop")) {
            for (int[] page : new int[][]{{0, 20}, {0, 2}, {1, 2}, {2, 2}, {9, 2}, {0, 1}}) {
                assertThat(sql.searchActive(query, page[0], page[1]))
                        .as("query '%s' page %d size %d", query, page[0], page[1])
                        .isEqualTo(jpa.searchActive(query, page[0], page[1]));
            }
        }
    }

    @Test
    void detailMatchesTheJpaQueryForEveryStatus() {
        for (Long id : jdbc.queryForList("SELECT id FROM products", Long.class)) {
            assertThat(sql.findById(id)).isEqualTo(jpa.findById(id));
        }
        assertThat(sql.findById(-1L)).isEmpty();
    }
}
