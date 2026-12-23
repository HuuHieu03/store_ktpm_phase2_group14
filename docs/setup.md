# Cài đặt và chạy

Lệnh ghi theo Linux/macOS. Trên Windows dùng PowerShell, đổi `bash mvnw` thành `.\mvnw.cmd` và `python3` thành `python`.

| Muốn làm gì | Đọc mục |
|---|---|
| Chạy nhanh để thử API | [1. Chạy với H2](#1-chạy-với-h2) |
| Chạy đủ hệ thống: web, 2 backend, MySQL, Redis | [2. Chạy bằng Docker](#2-chạy-bằng-docker) |
| Bật replica, giám sát, Cloudflare | [3. Phần bật thêm](#3-phần-bật-thêm) |
| Đổi giới hạn, thời gian chờ | [4. Cấu hình](#4-cấu-hình) |
| Thử tính năng, gọi API | [5. Dùng thử API](#5-dùng-thử-api) |
| Chạy test, đo tải | [6. Kiểm thử](#6-kiểm-thử) |

## 1. Chạy với H2

Cần Git và JDK 21. Dữ liệu nằm trong RAM, tắt là mất.

```bash
bash mvnw spring-boot:run
```

Chờ log `Started`, rồi mở [Swagger](http://localhost:18080/swagger-ui.html). Tài khoản admin có sẵn: `admin@example.com` / `Admin@123`.

Dùng IntelliJ: chọn SDK và Maven Runner JDK 21, chạy `SalesServiceApplication`, không bật profile `mysql`.

## 2. Chạy bằng Docker

Cần Docker đang chạy (trên Windows là Docker Desktop, chế độ Linux Engine).

**Bước 1.** Tạo file `.env`:

```bash
cp .env.example .env
```

**Bước 2.** Điền vào `.env`. File này không được commit.

| Biến | Điền gì |
|---|---|
| `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` | Mật khẩu tự chọn |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | Tài khoản admin đầu tiên. Mật khẩu ít nhất 12 ký tự, đủ chữ hoa, chữ thường, số và ký tự đặc biệt, tối đa 72 byte |
| `JWT_SECRET` | Kết quả của lệnh tạo khóa dưới đây |

Tạo khóa trên Linux/macOS:

```bash
openssl rand -base64 48
```

Trên Windows:

```powershell
$jwtBytes = New-Object byte[] 48
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($jwtBytes)
[Convert]::ToBase64String($jwtBytes)
$rng.Dispose()
```

**Bước 3.** Chạy:

```bash
docker compose up --build -d --wait --wait-timeout 240
```

**Bước 4.** Mở [127.0.0.1:18081](http://127.0.0.1:18081). Trang web và API dùng chung cổng này, và chỉ máy đang chạy vào được.

Lưu ý:

- Admin đầu tiên chỉ được tạo khi bảng `users` còn trống. Hãy điền trước khi đăng ký khách đầu tiên.
- Đổi mật khẩu trong `.env` không đổi mật khẩu đã lưu trong database.
- Cổng 18081 bận thì đổi `API_HOST_PORT`.
- Bản Docker tắt Swagger. Xem API ở bản H2 hoặc trong [openapi.json](openapi.json).

## 3. Phần bật thêm

### 3.1 Xem dữ liệu trong MySQL và Redis

Mặc định hai cổng này đóng. Mở ra trên máy đang chạy:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up -d
```

MySQL Workbench: host `127.0.0.1`, cổng `3309`, schema `single_store_team`, tài khoản theo `MYSQL_USER` và `MYSQL_PASSWORD`.

### 3.2 Replica và backup

Thêm `MYSQL_REPLICATION_PASSWORD` vào `.env`, rồi chạy:

```bash
docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
```

- Danh sách, tìm kiếm và chi tiết sản phẩm đọc từ replica khi nó chậm không quá 500 ms. Mọi phần khác đọc MySQL chính.
- Khách thấy giá mới chậm nhất khoảng 750 ms sau khi admin sửa.
- Tắt đọc từ replica bằng `READ_REPLICA_ENABLED=false`.
- Cách chuyển sang replica khi MySQL chính chết: xem đầu file [compose.replication.yaml](../compose.replication.yaml). **Phải làm đúng thứ tự**,
  sai thứ tự có thể mất đơn.

### 3.3 Giám sát

Thêm `GRAFANA_ADMIN_PASSWORD` vào `.env`, rồi chạy:

```bash
docker compose -f compose.yaml -f compose.monitoring.yaml up --build -d --wait
```

| Trang | Địa chỉ | Có gì |
|---|---|---|
| Grafana | [127.0.0.1:3000](http://127.0.0.1:3000), tài khoản `admin` | 11 biểu đồ chính và 6 biểu đồ điều tra |
| Prometheus | [127.0.0.1:9090/alerts](http://127.0.0.1:9090/alerts) | 7 cảnh báo, mỗi cảnh báo ghi việc cần làm |

Ý nghĩa từng biểu đồ: mục 5 của [yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md).

**Dò một request lỗi:** mọi response có header `X-Request-Id`, body lỗi có `requestId` cùng giá trị. Thay `<requestId>` rồi chạy:

```bash
docker compose logs --no-log-prefix nginx api-1 api-2 | grep -F <requestId>
```

Dòng của Nginx cho biết backend nào xử lý (`upstream=`) và mất bao lâu (`urt=`).

Các địa chỉ `/actuator/health/liveness`, `/actuator/health/readiness` và `/actuator/prometheus` nằm ở cổng 8081 trong mạng Docker, không mở ra ngoài.

### 3.4 Xác minh người thật (Cloudflare Turnstile)

Tắt khi chưa đặt khóa. Để bật: tạo widget trên Cloudflare, điền `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY`, `TURNSTILE_HOSTNAMES` vào `.env`,
rồi chạy lại `docker compose up -d`.

- Chỉ điền một trong hai khóa thì backend không khởi động.
- Chưa có tài khoản Cloudflare thì dùng [khóa thử](https://developers.cloudflare.com/turnstile/troubleshooting/testing/); khóa này cho mọi người qua.
- Đăng nhập chậm hơn khoảng 2 giây hoặc đăng ký trả 503 thì kiểm DNS của Docker: mục 5 của
  [worklog tổng kết](../worklogs/2026-12-23_hieunh_docs_phase2-status-summary.md).
- Các script `verify_*` và kịch bản tải cần tắt phần này.

### 3.5 Đưa ra Internet (Cloudflare Tunnel)

Có HTTPS mà không phải mở cổng. Không có tên miền thì dùng địa chỉ tạm:

```bash
docker compose -f compose.yaml -f compose.cloudflare.yaml --profile quick up --build -d --wait
```

Xem địa chỉ được cấp:

```bash
docker compose -f compose.yaml -f compose.cloudflare.yaml logs quick-tunnel | grep trycloudflare.com
```

Có tên miền riêng: xem đầu file [compose.cloudflare.yaml](../compose.cloudflare.yaml). Không chạy đo tải qua đường hầm này.

## 4. Cấu hình

Đổi trong `.env` rồi chạy lại `docker compose up -d`, không cần build.

**Giới hạn mỗi khách.** Vượt thì API trả 409 kèm lý do.

| Biến | Mặc định | Ý nghĩa |
|---|---:|---|
| `ORDER_MAX_PENDING` | 10 | Số đơn chờ một khách có cùng lúc |
| `FLASH_SALE_MAX_PER_CUSTOMER` | 5 | Số suất một khách mua trong một đợt Flash Sale; hủy đơn thì trả lại |
| `CART_MAX_PRODUCTS` | 50 | Số loại sản phẩm trong giỏ. `compose.yaml` không truyền biến này |
| `ORDER_EXPIRY_ENABLED` | bật (Docker), tắt (chạy jar) | Tự hủy đơn chờ quá hạn và hoàn kho, kể cả đơn cũ |
| `ORDER_PENDING_TTL` | 30m | Thời hạn của đơn chờ |

**Giới hạn theo IP.** Đăng nhập, đăng ký và đổi mật khẩu: 20 lần/phút mỗi IP cho mỗi API. IP lấy từ header đặt trong `AUTH_CLIENT_IP_HEADER`;
Docker đặt sẵn `X-Real-IP`, do Nginx ghi đè. Chạy jar không qua Nginx thì để trống biến này.

**Thời gian chờ MySQL.**

| Biến | Mặc định | Ý nghĩa |
|---|---:|---|
| `DB_POOL_WAIT_MS` | 3000 | Chờ lấy kết nối từ pool |
| `DB_CONNECT_TIMEOUT_MS` | 2000 | Mở một kết nối mới |
| `DB_SOCKET_TIMEOUT_MS` | 10000 | Chờ MySQL trả lời một câu SQL; 0 là không giới hạn |
| `ORDER_PLACEMENT_TIMEOUT` | 5s | Hạn một lần ghi đơn (đặt, hủy, đổi trạng thái); quá thì trả 503 |

Giữ tổng `DB_POOL_WAIT_MS` + `ORDER_PLACEMENT_TIMEOUT` + `DB_SOCKET_TIMEOUT_MS` dưới 20 giây, vì trang web ngừng chờ sau 20 giây.

**Đối soát dữ liệu:** `DATA_CHECK_INTERVAL`, mặc định 5 phút.

## 5. Dùng thử API

Đặc tả đầy đủ 35 thao tác: [openapi.json](openapi.json). Có ba cách xem:

- Gọi API thật: [Swagger của bản H2](http://localhost:18080/swagger-ui.html).
- Chỉ xem: mở [api-preview.html](api-preview.html) rồi chọn `openapi.json`.
- Dán `openapi.json` vào [Swagger Editor](https://editor.swagger.io/).

Trong Swagger: đăng nhập qua `POST /api/auth/login`, chép `accessToken` vào ô **Authorize**, không thêm chữ Bearer.

**Luồng thử nhanh.** Dùng SKU và email mới, thay ID bằng giá trị thật trả về:

1. Admin tạo sản phẩm bằng `POST /api/products`:

   ```json
   {"sku": "DEMO-001", "name": "Demo", "price": 120000, "stockQuantity": 10}
   ```

2. Đăng ký khách bằng `POST /api/auth/register`, rồi đổi token trong **Authorize** sang token của khách:

   ```json
   {"fullName": "Khách demo", "email": "demo-001@example.test", "password": "DemoCustomer@123"}
   ```

3. Khách đặt hàng bằng `POST /api/orders`:

   ```json
   {"recipientName": "Khách demo", "recipientPhone": "0901234567", "shippingAddress": "123 Demo",
    "items": [{"productId": 1, "quantity": 2}]}
   ```

   Kết quả mong đợi: 201, trạng thái `PENDING`, tổng tiền 240.000. Xem lại sản phẩm thấy kho 10 → 8.
4. Hủy bằng `PATCH /api/orders/{id}/cancel`, không cần body. Kết quả: `CANCELLED`, kho về 10.
5. Thử giỏ: `PUT /api/cart/items/{productId}` với `{"quantity": 2}`, rồi `POST /api/cart/checkout` với ba trường người nhận như bước 3.
   Kết quả: có đơn mới, giỏ trống.

Có sẵn file cho IntelliJ HTTP Client, chọn môi trường `h2`: [order-demo.http](order-demo.http), [checkout-demo.http](checkout-demo.http).

## 6. Kiểm thử

Unit test, luật kiến trúc và integration test trên H2, giống CI:

```bash
bash mvnw -B verify
```

Test của các script và báo cáo tải:

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
```

```bash
python3 -m unittest performance.test_report performance.test_obs_metrics
```

Kiểm hệ thống Docker đang chạy:

| Script | Kiểm gì | Lưu ý |
|---|---|---|
| `scripts/verify_mysql.py --base-url http://localhost:18081` | Schema và API trên MySQL | Thêm `--exercise-orders`, `--exercise-cart` thì **tạo đơn và trừ kho thật** |
| `scripts/verify_edge.py` | Chỉ mở một cổng | |
| `scripts/verify_replication.py` | Chép dữ liệu, backup, khôi phục | Cần bật replica |
| `scripts/verify_read_replica.py` | Đọc danh mục từ replica | Cần `AUTH_RATE_LIMIT_ENABLED=false` |
| `scripts/verify_db_timeouts.py --all` | Tắt và treo MySQL thật | Dùng hệ thống tạm riêng, khoảng 10 phút |
| `scripts/verify_observability.py --all` | Cảnh báo khi có sự cố thật | Dừng MySQL, Redis và backend trong lúc chạy |

Báo cáo test Java nằm ở `target/surefire-reports` và `target/failsafe-reports`. H2 không giống MySQL về khóa dòng, nên thay đổi luồng
đơn và kho phải kiểm thêm trên MySQL.

Đo tải trên Kaggle: [performance/README.md](../performance/README.md). Các bài kiểm theo yêu cầu: [kich-ban-kiem-thu.md](kich-ban-kiem-thu.md).
