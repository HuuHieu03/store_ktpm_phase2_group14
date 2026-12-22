package vn.edu.sales.infrastructure.persistence.product;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;

import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * Spec L9 AC-1, AC-5, AC-7: catalog reads go to the preferred server and survive losing either one.
 * Two separate H2 databases stand in for the primary and the replica; they hold different prices for the
 * same product, so each result shows which server answered.
 */
class ReplicaRoutingProductCatalogTest {
    private JdbcTemplate primary;
    private JdbcTemplate replica;
    private final JdbcTemplate down = new JdbcTemplate(new DriverManagerDataSource("jdbc:h2:tcp://127.0.0.1:1/nowhere"));
    private final AtomicBoolean preferReplica = new AtomicBoolean(true);

    @BeforeEach
    void createServers() {
        primary = server("primary", "100.00");
        replica = server("replica", "90.00");
    }

    private static JdbcTemplate server(String name, String price) {
        JdbcTemplate jdbc = new JdbcTemplate(new DriverManagerDataSource(
                "jdbc:h2:mem:routing-" + name + ";MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE", "sa", ""));
        jdbc.execute("DROP TABLE IF EXISTS products");
        jdbc.execute("CREATE TABLE products (id BIGINT PRIMARY KEY, sku VARCHAR(64), name VARCHAR(160), "
                + "description VARCHAR(1000), price DECIMAL(15,2), stock_quantity INT, status VARCHAR(20), version BIGINT)");
        jdbc.update("INSERT INTO products VALUES (1, 'KB-1', 'Keyboard', '', " + price + ", 5, 'ACTIVE', 0)");
        return jdbc;
    }

    private ReplicaRoutingProductCatalog catalog(JdbcTemplate primaryJdbc, JdbcTemplate replicaJdbc) {
        return new ReplicaRoutingProductCatalog(primaryJdbc, replicaJdbc, preferReplica::get, new PassThroughProductCache());
    }

    private static String price(ProductPage page) {
        return page.items().get(0).price().toPlainString();
    }

    @Test
    void readsFromReplicaWhenItIsFreshEnough() {
        var catalog = catalog(primary, replica);

        assertThat(price(catalog.searchActive("", 0, 20))).isEqualTo("90.00");
        assertThat(catalog.findById(1L)).map(Product::price).map(Object::toString).contains("90.00");
    }

    @Test
    void readsFromPrimaryWhenReplicaIsBehind() {
        preferReplica.set(false);

        assertThat(price(catalog(primary, replica).searchActive("key", 0, 20))).isEqualTo("100.00");
    }

    @Test
    void fallsBackToPrimaryWhenReplicaFails() {
        var catalog = catalog(primary, down);

        assertThat(price(catalog.searchActive("", 0, 20))).isEqualTo("100.00");
        assertThat(catalog.findById(1L)).isPresent();
    }

    @Test
    void fallsBackToReplicaWhenPrimaryFails() {
        preferReplica.set(false);
        var catalog = catalog(down, replica);

        assertThat(price(catalog.searchActive("", 0, 20))).isEqualTo("90.00");
    }

    /** Answers like a server whose queries all run past the query timeout. */
    private static JdbcTemplate overloaded() {
        return new JdbcTemplate() {
            @Override
            public <T> List<T> query(String sql, RowMapper<T> rowMapper, Object... args) {
                throw new QueryTimeoutException("Statement cancelled due to timeout");
            }
        };
    }

    @Test
    void slowQueryIsNotRunAgainOnTheOtherServer() {
        AtomicInteger primaryQueries = new AtomicInteger();
        JdbcTemplate countingPrimary = new JdbcTemplate(primary.getDataSource()) {
            @Override
            public <T> List<T> query(String sql, RowMapper<T> rowMapper, Object... args) {
                primaryQueries.incrementAndGet();
                return super.query(sql, rowMapper, args);
            }
        };
        var catalog = catalog(countingPrimary, overloaded());

        assertThatThrownBy(() -> catalog.searchActive("", 0, 20)).isInstanceOf(QueryTimeoutException.class);
        assertThatThrownBy(() -> catalog.findById(1L)).isInstanceOf(QueryTimeoutException.class);
        assertThat(primaryQueries).hasValue(0);
    }

    @Test
    void failsWithTheOriginalErrorWhenBothServersAreDown() {
        var catalog = catalog(down, down);

        assertThatThrownBy(() -> catalog.searchActive("", 0, 20))
                .isInstanceOf(DataAccessException.class)
                .satisfies(error -> assertThat(error.getSuppressed()).hasSize(1));
    }
}
