# Kiến trúc hệ thống

Backend REST của một cửa hàng: tài khoản, sản phẩm, tồn kho, giỏ hàng, đặt hàng, vòng đời đơn và Flash Sale.
Chi tiết từng phần nằm trong [modules/](#7-tài-liệu-từng-phần).

## 1. Trước và sau cải tiến

**Trước (cuối Phase 1):** một backend, một MySQL. Backend chết là mất dịch vụ; mọi lượt xem sản phẩm đều đọc database.

```mermaid
flowchart LR
    K["Trình duyệt"] --> A["1 backend instance"] --> D[("MySQL")]
```

**Sau:** hai backend sau Nginx, dùng chung Redis và MySQL. Nét đứt là phần bật thêm khi cần.

```mermaid
flowchart LR
    K["Trình duyệt"] --> N["Nginx<br/>web tĩnh, chia tải<br/>cổng duy nhất 18081"]
    I["Khách từ Internet"] -.-> CF["Cloudflare Tunnel"] -.-> N
    N --> A1["Backend instance 1"]
    N --> A2["Backend instance 2"]
    A1 --> R[("Redis<br/>cache, token thu hồi,<br/>bộ đếm đăng nhập")]
    A2 --> R
    A1 --> M[("MySQL chính")]
    A2 --> M
    M -. "chép liên tục" .-> MR[("MySQL replica<br/>chỉ đọc")]
    MR -.-> B["Backup định kỳ"]
    A1 -. "đọc danh mục" .-> MR
    A2 -. "đọc danh mục" .-> MR
    P["Prometheus + Grafana"] -. "đọc số đo" .-> A1
    P -.-> A2
```

| | Trước | Sau |
|---|---|---|
| Backend | 1 | 2, sau Nginx |
| Cache, token thu hồi, bộ đếm | Không có | Redis dùng chung |
| Database | 1 MySQL, không backup | MySQL chính; thêm replica và backup khi bật `compose.replication.yaml` |
| Cổng mở trên máy chủ | API và MySQL | Một cổng web, chỉ `127.0.0.1` |
| Giám sát | Không có | Health thật, mã tra cứu request; dashboard và 7 cảnh báo khi bật `compose.monitoring.yaml` |

## 2. Các file triển khai

| File | Thêm gì | Mặc định |
|---|---|---|
| `compose.yaml` | Nginx, 2 backend instance, Redis, MySQL | Bật |
| `compose.replication.yaml` | Replica, backup, đọc danh mục từ replica | Tắt |
| `compose.monitoring.yaml` | Prometheus, Grafana, cảnh báo | Tắt |
| `compose.cloudflare.yaml` | Đường hầm Cloudflare, có HTTPS | Tắt |
| `compose.dev.yaml` | Mở cổng MySQL và Redis trên máy đang chạy | Tắt |

Cách chạy: [setup.md](setup.md).

## 3. Các lớp trong backend

Kiểu kiến trúc: một khối (monolith), chia lớp theo Ports & Adapters (hexagonal).

```mermaid
flowchart LR
    F["Filter<br/>chặn request không hợp lệ"] --> C["Controller"]
    C --> S["Service"]
    S --> DM["Domain<br/>luật và trạng thái"]
    S --> P["Port"]
    A["Adapter"] -. "cài đặt" .-> P
    A --> X[("MySQL, Redis")]
```

| Lớp | Package | Có gì |
|---|---|---|
| Filter | `infrastructure.security` | Giới hạn tần suất, Turnstile, kiểm JWT |
| Controller | `api` | Các REST endpoint |
| Service | `application.services` | Đặt hàng, giỏ hàng, tồn kho... |
| Domain | `domain` | Trạng thái đơn, luật chuyển trạng thái, lỗi nghiệp vụ |
| Port | `application.port.out` | Các interface |
| Adapter | `infrastructure` | Code JPA, JDBC, Redis, bảo mật |

Bốn luật dưới đây do [ArchitectureTest](../src/test/java/vn/edu/sales/ArchitectureTest.java) kiểm; vi phạm thì CI đỏ:

1. Service và Port chỉ phụ thuộc Java thuần và Domain; không dùng Spring hay JPA.
2. Domain chỉ phụ thuộc Java thuần.
3. Controller không gọi thẳng Adapter hay phần cấu hình (`config`).
4. Adapter không gọi Controller hay `config`.

**Được:** đổi cache từ Caffeine sang Redis, hay thêm replica, mà không sửa Controller hay hợp đồng API.
**Mất:** nhiều Port hơn, và phải tự nối các Service trong `config/ApplicationBeanConfig.java`.

## 4. Trạng thái dùng chung

Backend không giữ trạng thái quan trọng trong RAM, nên request đi vào backend nào cũng được.

| Dữ liệu | Nằm ở | Khi Redis chết |
|---|---|---|
| Đơn, kho, giỏ, khóa chống trùng đơn | MySQL | Không ảnh hưởng |
| Cache sản phẩm | Redis | Đọc thẳng database |
| Token đã thu hồi | Redis | Coi như chưa thu hồi, tối đa 15 phút |
| Bộ đếm đăng nhập | Redis | Mỗi backend tự đếm |
| Danh sách Flash Sale để hiển thị | RAM từng backend, 5 giây | Không ảnh hưởng |

## 5. Dữ liệu

Mười bảng, tạo bằng Flyway V1 đến V6 trong [db/migration](../src/main/resources/db/migration).
Sơ đồ chỉ ghi các cột chính.

```mermaid
erDiagram
    users ||--o{ orders : "đặt"
    users ||--o{ cart_items : "có"
    users ||--o{ idempotency_keys : "gửi"
    products ||--o{ cart_items : "nằm trong"
    products ||--o{ order_items : "được mua"
    products ||--o{ inventory_movements : "biến động"
    products ||--o{ flash_sales : "giảm giá"
    orders ||--|{ order_items : "gồm"
    orders ||--o{ inventory_movements : "gây ra"
    orders ||--o{ order_status_history : "đổi trạng thái"
    orders ||--o{ idempotency_keys : "kết quả"
    orders ||--o{ flash_sale_orders : "dùng suất"
    flash_sales ||--o{ flash_sale_orders : "cấp suất"

    users {
        bigint id PK
        varchar email UK
        varchar password_hash
        enum role
        enum status
    }
    products {
        bigint id PK
        varchar sku UK
        decimal price
        int stock_quantity
        enum status
        bigint version
    }
    orders {
        bigint id PK
        varchar order_code UK
        bigint user_id FK
        enum status
        decimal total_amount
    }
    order_items {
        bigint id PK
        bigint order_id FK
        bigint product_id FK
        varchar product_name
        decimal unit_price
        int quantity
    }
    cart_items {
        bigint user_id PK,FK
        bigint product_id PK,FK
        int quantity
    }
    inventory_movements {
        bigint id PK
        bigint product_id FK
        bigint order_id FK
        enum movement_type
        int quantity_change
        int stock_before
        int stock_after
    }
    idempotency_keys {
        bigint user_id PK,FK
        varchar idem_key PK
        char request_hash
        bigint order_id FK
    }
    order_status_history {
        bigint id PK
        bigint order_id FK
        enum from_status
        enum to_status
        enum actor_type
        bigint actor_user_id FK
        varchar reason
    }
    flash_sales {
        bigint id PK
        bigint product_id FK
        decimal sale_price
        bigint starts_ms
        bigint ends_ms
        int quota
        int sold
        boolean stopped
    }
    flash_sale_orders {
        bigint order_id PK,FK
        bigint sale_id PK,FK
        int quantity
    }
```

## 6. Pattern và tactic đã dùng

| Thuộc tính | Pattern / tactic | Ở đâu |
|---|---|---|
| Đúng dữ liệu | Idempotency Key, UPDATE nguyên tử, khóa theo thứ tự cố định | [Đặt hàng](modules/order-placement.md) |
| Đúng dữ liệu | Optimistic concurrency | [Sản phẩm](modules/product.md), [Vòng đời đơn](modules/order-lifecycle.md) |
| Đúng dữ liệu | Audit log, đối soát định kỳ | [Tồn kho](modules/inventory.md), [Vòng đời đơn](modules/order-lifecycle.md) |
| Sẵn sàng | Redundancy, Circuit breaker, Fail fast, Failover thủ công | [Hạ tầng](modules/infrastructure.md) |
| Sẵn sàng | Competing Consumers (`SKIP LOCKED`) | [Vòng đời đơn](modules/order-lifecycle.md) |
| Hiệu năng | Cache-aside, Read replica | [Sản phẩm](modules/product.md), [Hạ tầng](modules/infrastructure.md) |
| Hiệu năng | Bulkhead | [Tài khoản](modules/auth.md) |
| Bảo mật | Throttling, Revoke access, Limit exposure | [Tài khoản](modules/auth.md), [Hạ tầng](modules/infrastructure.md) |
| Quan sát | Health Endpoint Monitoring, Correlation ID | [Hạ tầng](modules/infrastructure.md) |
| Dễ sửa | Ports & Adapters, tách service theo nhiệm vụ | Mục 3, [Vòng đời đơn](modules/order-lifecycle.md) |

Khi hai thuộc tính xung đột, thứ tự ưu tiên là: đúng dữ liệu, sẵn sàng, hiệu năng, bảo mật. Lý do ở mục 2 của
[yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md).

## 7. Tài liệu từng phần

| Phần | Nội dung |
|---|---|
| [auth.md](modules/auth.md) | Đăng nhập, JWT, giới hạn tần suất, Turnstile |
| [product.md](modules/product.md) | Cache, tìm kiếm, sửa sản phẩm, Flash Sale |
| [inventory.md](modules/inventory.md) | Điều chỉnh kho, lịch sử kho, đối soát |
| [cart.md](modules/cart.md) | Thêm vào giỏ, thanh toán giỏ |
| [order-placement.md](modules/order-placement.md) | Trừ kho, chống trùng đơn, giới hạn mua |
| [order-lifecycle.md](modules/order-lifecycle.md) | Hủy đơn, đổi trạng thái, tra cứu |
| [infrastructure.md](modules/infrastructure.md) | Nginx, 2 backend, Redis, replica, giám sát, Cloudflare |

Bảng tổng các vấn đề: [problems-and-solutions.md](problems-and-solutions.md). Số đo: [results.md](results.md).

## 8. Giới hạn đã biết

- Một Nginx và một MySQL chính trên cùng một máy, nên máy chết là ngừng dịch vụ. Chuyển sang replica phải làm tay.
- SQL trừ kho, giỏ và khóa chống trùng viết riêng cho MySQL.
- Một SKU nóng chỉ bán được khoảng 38–50 đơn/giây; thêm backend không giúp, vì mọi đơn chờ cùng một dòng kho.
- Bản chạy ở `localhost` không có HTTPS; chỉ có khi đi qua Cloudflare.
