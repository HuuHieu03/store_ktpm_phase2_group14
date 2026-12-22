-- UTC epoch milliseconds keep the same sale window across DB session time zones.
CREATE TABLE flash_sales (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    product_id BIGINT NOT NULL,
    sale_price DECIMAL(15,2) NOT NULL CHECK (sale_price > 0),
    starts_ms BIGINT NOT NULL,
    ends_ms BIGINT NOT NULL,
    quota INT NOT NULL CHECK (quota > 0),
    sold INT NOT NULL DEFAULT 0,
    stopped BOOLEAN NOT NULL DEFAULT FALSE,
    CHECK (starts_ms < ends_ms),
    CHECK (sold >= 0 AND sold <= quota),
    FOREIGN KEY (product_id) REFERENCES products(id)
);
CREATE INDEX idx_flash_product_time ON flash_sales(product_id, ends_ms, starts_ms);
CREATE INDEX idx_flash_end ON flash_sales(ends_ms);

CREATE TABLE flash_sale_orders (
    order_id BIGINT NOT NULL,
    sale_id BIGINT NOT NULL,
    quantity INT NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, sale_id),
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
    FOREIGN KEY (sale_id) REFERENCES flash_sales(id)
);
