package vn.edu.sales.infrastructure.persistence.product;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.dao.RecoverableDataAccessException;
import org.springframework.dao.TransientDataAccessResourceException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import vn.edu.sales.application.port.out.ProductCatalog;
import vn.edu.sales.application.port.out.ProductPage;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;

import java.util.List;
import java.util.Optional;
import java.util.function.BooleanSupplier;
import java.util.function.Function;

/**
 * Public catalog reads served from the read replica when it is fresh enough, from the primary otherwise
 * (spec L9). A read that cannot reach the chosen server (down, refusing connections, connection lost) is
 * retried once on the other one, so losing either server does not fail catalog reads. A read that is merely
 * slow (query timeout) is not retried: when both servers are overloaded, running it a second time only adds
 * load (first Kaggle run: 17% of searches failed that way while the primary-only setup just got slower).
 *
 * <p>The SQL matches {@code SpringDataProductRepository.searchByStatus} and {@code findById};
 * {@code ProductCatalogSqlTest} checks that both return the same results.
 */
public class ReplicaRoutingProductCatalog implements ProductCatalog {
    private static final Logger log = LoggerFactory.getLogger(ReplicaRoutingProductCatalog.class);
    private static final String COLUMNS = "id, sku, name, description, price, stock_quantity, status, version";
    private static final String MATCH = "status = 'ACTIVE' AND (? = '' OR LOWER(name) LIKE LOWER(CONCAT('%', ?, '%'))"
            + " OR LOWER(sku) LIKE LOWER(CONCAT('%', ?, '%')))";
    private static final RowMapper<Product> PRODUCT = (rs, row) -> new Product(
            rs.getLong("id"), rs.getString("sku"), rs.getString("name"), rs.getString("description"),
            rs.getBigDecimal("price"), rs.getInt("stock_quantity"), ProductStatus.valueOf(rs.getString("status")),
            rs.getLong("version"));

    private final JdbcTemplate primary;
    private final JdbcTemplate replica;
    private final BooleanSupplier preferReplica;
    private final ProductCache cache;

    public ReplicaRoutingProductCatalog(JdbcTemplate primary, JdbcTemplate replica, BooleanSupplier preferReplica,
                                        ProductCache cache) {
        this.primary = primary;
        this.replica = replica;
        this.preferReplica = preferReplica;
        this.cache = cache;
    }

    @Override
    public ProductPage searchActive(String normalizedQuery, int page, int size) {
        String query = normalizedQuery == null ? "" : normalizedQuery.trim();
        return cache.getOrLoadPage(query, page, size, () -> read(jdbc -> loadPage(jdbc, query, page, size)));
    }

    @Override
    public Optional<Product> findById(Long id) {
        return cache.getOrLoadCatalogDetail(id, () -> read(jdbc -> jdbc.query(
                "SELECT " + COLUMNS + " FROM products WHERE id = ?", PRODUCT, id).stream().findFirst()));
    }

    private static ProductPage loadPage(JdbcTemplate jdbc, String query, int page, int size) {
        List<Product> items = jdbc.query("SELECT " + COLUMNS + " FROM products WHERE " + MATCH
                + " ORDER BY id DESC LIMIT ? OFFSET ?", PRODUCT, query, query, query, size, (long) page * size);
        Long total = jdbc.queryForObject("SELECT COUNT(*) FROM products WHERE " + MATCH, Long.class,
                query, query, query);
        long totalElements = total == null ? 0 : total;
        int totalPages = (int) Math.ceil((double) totalElements / size);
        return new ProductPage(items, page, size, totalElements, totalPages);
    }

    /** The server could not be used at all, as opposed to a query that ran but failed or took too long. */
    static boolean isConnectionFailure(DataAccessException failure) {
        return failure instanceof DataAccessResourceFailureException
                || failure instanceof TransientDataAccessResourceException
                || failure instanceof RecoverableDataAccessException;
    }

    private <T> T read(Function<JdbcTemplate, T> work) {
        boolean replicaFirst = preferReplica.getAsBoolean();
        try {
            return work.apply(replicaFirst ? replica : primary);
        } catch (DataAccessException firstFailure) {
            if (!isConnectionFailure(firstFailure)) throw firstFailure;
            log.warn("Catalog read failed on the {}, retrying on the {}: {}", replicaFirst ? "replica" : "primary",
                    replicaFirst ? "primary" : "replica", firstFailure.toString());
            try {
                return work.apply(replicaFirst ? primary : replica);
            } catch (DataAccessException secondFailure) {
                firstFailure.addSuppressed(secondFailure);
                throw firstFailure;
            }
        }
    }
}
