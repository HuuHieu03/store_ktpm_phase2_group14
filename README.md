# Single Store Service

Backend REST cho một cửa hàng: công bố sản phẩm, nhận đơn, đặt đơn,  quản lý tồn kho và theo dõi đơn hàng.
> **Dự án học tập:** Đây là bài tập lớn môn Kiến trúc phần mềm, Phase 2, do nhóm 14 thực hiện.
> Mục tiêu là giải quyết những vấn đề xảy ra và cải tiến kiến trúc của một hệ thống có sẵn.
> Cửa hàng, sản phẩm và đơn hàng đều là dữ liệu giả lập. Hệ thống không có thanh toán thật và không dùng để kinh doanh.

Đặc tả gốc: [Docs Phase 1](https://docs.google.com/document/d/1xJSMMyIZH-bQcznc303Pgg2bISfpnnQMS04c3AmLzeQ/edit?tab=t.0#heading=h.bu5gafmtg044).

## 1. Kết quả nổi bật

| | Trước | Sau |
|---|---:|---:|
| p95 xem sản phẩm, 400 user | 190 ms | 56 ms |
| p95 đặt hàng, 400 user | 230 ms | 150 ms |
| Lần gửi lại tạo đơn trùng | 1.903 / 1.903 | 0 / 3.505 |
| Request lỗi khi mất 1 backend | 34,09% | 0% |
| Chờ lâu nhất khi MySQL chết | 60 giây | 4,2 giây |

Chưa đạt: một sản phẩm nóng chỉ bán được 35,3 đơn/giây (ngưỡng 45); giám sát tốn thêm 6,9–7,5 điểm % CPU (ngưỡng 5);
backend chết cần 35–45 giây để chạy lại (ngưỡng 30). Đăng nhập chậm hơn trước khi vượt 300 user. Môi trường đo và số đầy đủ: [docs/results.md](docs/results.md).

## 2. Kiến trúc

```mermaid
flowchart LR
    K["Trình duyệt"] --> N["Nginx<br/>web và chia tải"]
    N --> A1["Backend instance 1"]
    N --> A2["Backend instance 2"]
    A1 --> R[("Redis")]
    A2 --> R
    A1 --> M[("MySQL")]
    A2 --> M
    M -.-> MR[("Replica<br/>bật khi cần")]
```

Mỗi backend chia lớp theo Ports & Adapters: `Controller → Service → Port → Adapter → database`. Phần nghiệp vụ không phụ thuộc Spring;
luật này do test tự động kiểm. Chi tiết: [docs/architecture.md](docs/architecture.md).

## 3. Mục lục tài liệu

| Muốn biết | Đọc |
|---|---|
| Kiến trúc tổng, sơ đồ dữ liệu, pattern đã dùng | [architecture.md](docs/architecture.md) |
| Gặp vấn đề gì, giải quyết thế nào, đánh đổi gì | [problems-and-solutions.md](docs/problems-and-solutions.md) |
| Số đo trước và sau cải tiến | [results.md](docs/results.md) |
| Cài đặt, cấu hình, dùng thử, chạy test | [setup.md](docs/setup.md) |
| Đặc tả API | [openapi.json](docs/openapi.json) và [mục 6](#6-api) |
| Yêu cầu và ngưỡng đánh giá | [yeu-cau-va-chi-so.md](docs/yeu-cau-va-chi-so.md) |
| Kịch bản kiểm thử | [kich-ban-kiem-thu.md](docs/kich-ban-kiem-thu.md) |
| Kế hoạch và việc còn lại | [ke-hoach.md](docs/ke-hoach.md) |
| Quyết định kiến trúc (ADR) và nhật ký | [worklogs/](worklogs/README.md) |

**Từng nghiệp vụ và hạ tầng.** Mỗi file có kiến trúc, vấn đề - giải pháp, trade-off, kết quả, hạn chế.

| Nghiệp vụ | File |
|---|---|
| Tài khoản | [auth.md](docs/modules/auth.md) |
| Sản phẩm và Flash Sale | [product.md](docs/modules/product.md) |
| Tồn kho | [inventory.md](docs/modules/inventory.md) |
| Giỏ hàng | [cart.md](docs/modules/cart.md) |
| Đặt hàng | [order-placement.md](docs/modules/order-placement.md) |
| Vòng đời đơn | [order-lifecycle.md](docs/modules/order-lifecycle.md) |
| Hạ tầng  | [infrastructure.md](docs/modules/infrastructure.md) |

## 4. Nghiệp vụ

Phạm vi: một cửa hàng, một nguồn tồn kho cho mỗi sản phẩm, không có thanh toán online.

| Vai trò | Làm được gì |
|---|---|
| Khách chưa đăng nhập | Xem và tìm sản phẩm đang bán, đăng ký, đăng nhập |
| Khách đã đăng nhập  | Quản lý giỏ, đặt hàng, xem và tìm đơn của mình, hủy đơn đang chờ, đổi mật khẩu |
| Admin  | Quản lý sản phẩm, tồn kho và Flash Sale; xem mọi đơn, đổi trạng thái đơn |

- **Đơn hàng** đi theo `PENDING → CONFIRMED → SHIPPING → COMPLETED`. Khách chỉ hủy được khi còn `PENDING`; admin hủy được cả khi `CONFIRMED`.
  Đơn chờ quá 30 phút tự hủy. Hủy đơn thì hoàn kho.
- **Giá và tên sản phẩm** được lưu lại trong đơn tại lúc mua, sửa sản phẩm sau đó không đổi đơn cũ.
- **Tồn kho** chỉ đổi qua đặt hàng, hủy đơn hoặc phiếu điều chỉnh của admin. Mọi thay đổi đều có lịch sử.
- **Giỏ hàng** không giữ chỗ tồn kho. Thanh toán thành công thì giỏ mới bị xóa.
- **Xóa sản phẩm** là chuyển sang `INACTIVE`, không xóa dữ liệu.

## 5. Công nghệ

| Thành phần | Lựa chọn |
|---|---|
| Backend | Java 21, Spring Boot 3.5, Spring Security, JWT |
| Truy cập dữ liệu | Spring Data JPA và Spring JDBC; Flyway quản lý schema |
| Database | MySQL 8.4 khi chạy Docker, H2 khi phát triển |
| Cache và trạng thái chung | Redis 7; Caffeine khi không bật Redis |
| Frontend | React, Vite |
| Cổng vào | Nginx; Cloudflare Turnstile và Tunnel khi bật |
| Giám sát | Prometheus, Grafana |
| Kiểm thử | JUnit, ArchUnit, Locust trên Kaggle, GitHub Actions |
| Đóng gói | Maven Wrapper, Docker Compose |

## 6. API

35 thao tác. Request, response và mã lỗi đầy đủ ở [docs/openapi.json](docs/openapi.json).

### 6.1. Tài khoản

| Method | Đường dẫn | Quyền | Mục đích |
|---|---|---|---|
| POST | `/api/auth/register` | Public | Đăng ký tài khoản khách hàng |
| POST | `/api/auth/login` | Public | Đăng nhập, nhận JWT dùng trong 15 phút |
| POST | `/api/auth/logout` | Đã đăng nhập | Đăng xuất, thu hồi token đang dùng |
| POST | `/api/auth/logout-all` | Đã đăng nhập | Đăng xuất mọi thiết bị |
| GET | `/api/users/me` | Đã đăng nhập | Xem tài khoản đang đăng nhập |
| POST | `/api/users/me/password` | Đã đăng nhập | Đổi mật khẩu, thu hồi mọi token cũ |

### 6.2. Sản phẩm và Flash Sale

| Method | Đường dẫn | Quyền | Mục đích |
|---|---|---|---|
| GET | `/api/products` | Public | Danh sách sản phẩm, phân trang |
| GET | `/api/products/search` | Public | Tìm theo tên hoặc SKU, phân trang |
| GET | `/api/products/{id}` | Public | Chi tiết sản phẩm |
| POST | `/api/products` | ADMIN | Tạo sản phẩm |
| PUT | `/api/products/{id}` | ADMIN | Sửa tên, mô tả, giá; bắt buộc gửi `version` vừa đọc, lệch thì 409. Không sửa tồn kho |
| DELETE | `/api/products/{id}` | ADMIN | Ngừng bán (xóa mềm) |
| GET | `/api/flash-sales` | Public | Flash Sale đang và sắp diễn ra |
| GET | `/api/admin/flash-sales` | ADMIN | Toàn bộ lịch Flash Sale |
| POST | `/api/admin/flash-sales` | ADMIN | Tạo Flash Sale cho một sản phẩm |
| PATCH | `/api/admin/flash-sales/{id}/stop` | ADMIN | Dừng sớm một Flash Sale |

### 6.3. Giỏ hàng và đơn hàng

| Method | Đường dẫn | Quyền | Mục đích |
|---|---|---|---|
| GET | `/api/cart` | CUSTOMER | Xem giỏ |
| PUT | `/api/cart/items/{productId}` | CUSTOMER | Thêm hoặc đặt lại số lượng một món |
| DELETE | `/api/cart/items/{productId}` | CUSTOMER | Xóa một món |
| DELETE | `/api/cart` | CUSTOMER | Xóa cả giỏ |
| POST | `/api/cart/checkout` | CUSTOMER | Đặt hàng từ cả giỏ. Nên gửi kèm `Idempotency-Key` |
| POST | `/api/orders` | CUSTOMER | Đặt hàng trực tiếp. Nên gửi kèm `Idempotency-Key` |
| GET | `/api/orders/me` | CUSTOMER | Danh sách đơn của mình |
| GET | `/api/orders/me/search` | CUSTOMER | Tìm đơn của mình theo mã hoặc trạng thái |
| GET | `/api/orders/{id}` | CUSTOMER | Chi tiết đơn của mình |
| PATCH | `/api/orders/{id}/cancel` | CUSTOMER | Hủy đơn đang chờ; gửi lại vẫn trả 200, kho chỉ hoàn một lần |

### 6.4. Quản trị và hệ thống

| Method | Đường dẫn | Quyền | Mục đích |
|---|---|---|---|
| GET | `/api/admin/orders` | ADMIN | Danh sách đơn toàn hệ thống |
| GET | `/api/admin/orders/search` | ADMIN | Tìm đơn toàn hệ thống theo mã hoặc trạng thái |
| GET | `/api/admin/orders/{id}` | ADMIN | Chi tiết bất kỳ đơn nào |
| PATCH | `/api/admin/orders/{id}/status` | ADMIN | Đổi trạng thái; tùy chọn `expectedStatus` (lệch thì 409) và `reason` |
| GET | `/api/admin/orders/{id}/history` | ADMIN | Lịch sử trạng thái: ai, lúc nào, lý do |
| GET | `/api/admin/products/{productId}/inventory` | ADMIN | Lịch sử kho, mới nhất trước, tối đa 100 dòng mỗi trang |
| POST | `/api/admin/products/{productId}/inventory/adjustments` | ADMIN | Điều chỉnh kho tăng hoặc giảm, kèm lý do |
| GET | `/api/admin/metrics/redis-circuit-breaker` | ADMIN | Trạng thái circuit breaker của Redis |
| GET | `/api/health` | Public | Backend còn chạy hay không; không kiểm database |

## 7. Chạy nhanh

Mở terminal tại thư mục gốc của dự án (nơi có `pom.xml`).

### Cách 1: chạy với H2

Cần JDK 21. Dữ liệu nằm trong RAM, tắt là mất.

Bash (Linux, macOS, Git Bash):

```bash
bash mvnw spring-boot:run
```

PowerShell (Windows):

```powershell
.\mvnw.cmd spring-boot:run
```

Chờ log `Started`, mở [Swagger](http://localhost:18080/swagger-ui.html), đăng nhập `admin@example.com` / `Admin@123`.

### Cách 2: chạy đủ hệ thống bằng Docker

Gồm trang web, 2 backend, MySQL và Redis. Cần Docker đang chạy.

**Bước 1.** Tạo file `.env`.

Bash:

```bash
cp .env.example .env
```

PowerShell:

```powershell
Copy-Item .env.example .env
```

**Bước 2.** Điền mật khẩu và khóa vào `.env` theo [docs/setup.md, mục 2](docs/setup.md#2-chạy-bằng-docker).

**Bước 3.** Chạy, lệnh giống nhau trên Bash và PowerShell:

```bash
docker compose up --build -d --wait
```

Mở [127.0.0.1:18081](http://127.0.0.1:18081). Dừng hệ thống bằng `docker compose down`, dữ liệu vẫn được giữ.

### Giám sát

Dashboard, cảnh báo và cách tra log theo mã request: [docs/setup.md, mục 3.3](docs/setup.md#33-giám-sát).

## 8. Kiểm thử

Bash:

```bash
bash mvnw -B verify
```

PowerShell:

```powershell
.\mvnw.cmd -B verify
```

Chạy unit test, luật kiến trúc và integration test. Các bài kiểm trên MySQL và khi có sự cố: [docs/setup.md, mục 6](docs/setup.md#6-kiểm-thử).
