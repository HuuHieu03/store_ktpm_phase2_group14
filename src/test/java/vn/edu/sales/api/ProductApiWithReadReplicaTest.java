package vn.edu.sales.api;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import vn.edu.sales.application.port.out.ProductCatalog;
import vn.edu.sales.infrastructure.persistence.product.ReplicaRoutingProductCatalog;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Spec L9 AC-8: every public product API test also passes with the read replica switched on. H2 has no GTID,
 * so the freshness probe cannot reach the "primary" and reads go to the replica pool, which points at the
 * same in-memory database: the catalog SQL path is exercised end to end.
 */
@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:l9-product-api-replica;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "spring.jpa.hibernate.ddl-auto=create-drop",
        "app.seed.enabled=false",
        "app.read-replica.enabled=true",
        "app.read-replica.url=jdbc:h2:mem:l9-product-api-replica;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE"
})
@AutoConfigureMockMvc
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class ProductApiWithReadReplicaTest extends ProductApiTest {
    @Autowired
    private ProductCatalog catalog;

    @Test
    void catalogReadsGoThroughTheReplicaAwareCatalog() {
        assertThat(catalog).isInstanceOf(ReplicaRoutingProductCatalog.class);
    }
}
