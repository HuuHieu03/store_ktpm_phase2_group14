---
worklog_id: "WL-20261222-SONHA-001"
title: "ADR OBS-01: Kiểm tra sức khoẻ thật, số đo Prometheus/Grafana, cảnh báo và mã tra cứu request"
date: "2026-12-22"
author:
  name: "Hà Xuân Sơn"
  username: "Sonha"
  student_id: "Chưa ghi nhận"
  role: "Developer"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "infra"
status: "completed"
task_ref:
  issue: "OBS-01 (Q9 health thật + số đo + dashboard, Q10 correlation id trong kiến trúc đích)"
  branch: "feat/obs-01-observability-monitoring"
  commits:
    - "177e26b"
    - "282fbc6"
    - "558e13f"
    - "aaa689d"
tags:
  - "adr"
  - "observability"
  - "monitoring"
  - "health-endpoint-monitoring"
  - "correlation-id"
---

# ADR OBS-01: Giám sát hệ thống

**Trạng thái quyết định:** Chấp nhận (Mức 1). Kiểm gây lỗi trên Docker đạt 8/8 bước. **AC-14 (chi phí giám sát trên
Kaggle) không đạt ngưỡng CPU**: bật số đo làm CPU của BE tăng 12–32 điểm %, ngưỡng là 5. Mức 2 chưa làm.

## 1. Vấn đề

Hệ thống chạy 2 BE sau Nginx, MySQL, Redis, nhưng lúc chạy không biết nó khoẻ hay hỏng, chậm ở đâu, request lỗi đi qua
BE nào.

- `GET /api/health` luôn trả `UP` mà không kiểm gì; Docker dùng chính endpoint này làm healthcheck. MySQL chết thì BE
  vẫn "healthy".
- Không có số đo nào lúc chạy. Mọi số hiệu năng tới nay đều dựng lại sau khi chạy xong, từ CSV của runner Kaggle.
  Bộ đếm có sẵn (bulkhead BCrypt, `recordStats()` của Caffeine) chỉ test đọc được.
- Body lỗi `ApiError` không có mã tra cứu, Nginx không ghi request vào BE nào, log BE không có mã request hay tên BE.
- Redis lỗi thì BE âm thầm chạy dự phòng, chỉ để lại `log.warn`. Riêng thu hồi token *fail-open*: Redis chết thì token
  đã thu hồi vẫn dùng được, mà không ai biết lúc nào chuyện đó xảy ra.

## 2. Quyết định

| Vấn đề | Pattern / tactic | Đã làm |
|---|---|---|
| BE mất DB vẫn báo khoẻ | **Health Endpoint Monitoring**; tactic Monitor, Ping/echo | Actuator probe: `/actuator/health/liveness` (không chạm DB, Redis) và `/actuator/health/readiness`. Healthcheck Docker chuyển sang readiness |
| Hỏi sức khoẻ tốn truy vấn | Slide: "lưu kết quả, kiểm tra chạy nền" | `DatabaseReadinessProbe`: mỗi 5 s chạy `SELECT 1` trên **pool riêng 1 kết nối**, hạn 2 s; readiness chỉ trả kết quả đã lưu nên mỗi lần hỏi không tốn truy vấn |
| Redis lỗi không làm BE "chưa sẵn sàng" | Graceful degradation | Readiness chỉ xét MySQL. Redis lỗi thì đếm `store.redis.fallback{component}` (rate limit, cache, thu hồi token) |
| Không có số đo theo thời gian | Tactic **Monitor**: Micrometer → Prometheus (pull 5 s) → Grafana | Overlay `compose.monitoring.yaml`, dashboard dựng sẵn 21 panel (O-1..O-9) theo từng BE |
| Đếm lỗi theo `code` | Tactic **Exception** | `ApiErrorRecorder`: mỗi response lỗi (kể cả 401/403 của Spring Security, 429 rate limit) tăng `store.api.errors{code,status}` và ghi 1 dòng log |
| Lần một request qua 2 BE | **Correlation ID**; tactic Time stamp, Log Analysis | Nginx sinh `$request_id`, gửi `X-Request-Id` vào BE, ghi trong access log cùng BE đã xử lý. BE đưa mã vào MDC (mọi dòng log), header response và trường `requestId` của `ApiError` |
| Điểm giám sát không lộ ra ngoài | Tactic **Limit Exposure**, Gateway Routing | Actuator chạy cổng quản trị 8081, Nginx chỉ định tuyến cổng 8080; thêm lớp thứ hai `location ^~ /actuator/ { return 404; }` |
| Biết sự cố mà không cần ngồi nhìn | Cảnh báo Prometheus | C-1 BE mất liên lạc, C-2 BE chưa sẵn sàng, C-3 tỉ lệ 5xx > 1%/phút, C-4 thu hồi token đang dự phòng |

| Phương án | Vì sao không chọn |
|---|---|
| `DataSourceHealthIndicator` mặc định | Mỗi lần hỏi chạy 1 truy vấn trên pool chính; DB treo thì chờ tới `connectionTimeout` 30 s, phá hạn trả lời ≤ 5 s và tốn truy vấn theo số công cụ hỏi |
| Đưa Redis vào readiness | Redis chết thì cả 2 BE cùng 503 dù vẫn chạy được ở chế độ dự phòng: tự gây sập |
| Bảo vệ `/actuator` bằng JWT ADMIN | Prometheus phải giữ token, mà token hết hạn sau 15 phút |
| Tracing phân tán (OpenTelemetry, Zipkin) | Không có lời gọi service sang service; thêm collector và nơi lưu trace mà không cần |
| ELK/Loki cho log | Nặng, ngoài phạm vi; correlation id + `grep` đủ cho 2 BE |

Hexagonal giữ nguyên: Micrometer chỉ xuất hiện ở `api` và `infrastructure`; `application`, `domain` không biết gì về số
đo (4 luật ArchUnit xanh). API chỉ **thêm** header `X-Request-Id` và trường `requestId`, `GET /api/health` giữ nguyên,
`docs/openapi.json` vẫn 28 thao tác.

Chạy thử:

```bash
docker compose -f compose.yaml -f compose.monitoring.yaml up --build -d --wait   # Grafana :3000, Prometheus :9090
python3 scripts/verify_observability.py --all                                    # gây lỗi, ghi performance/results/<ts>_obs/
```

## 3. Kiểm chứng

### 3.1 Gây lỗi trên Docker (2 BE + Nginx + MySQL + Redis + Prometheus + Grafana)

Lượt chính thức [`20261222T042558Z_obs`](../performance/results/20261222T042558Z_obs/REPORT.md): **8/8 bước đạt**.

| Kiểm | Yêu cầu | Đo được |
|---|---|---|
| Dừng MySQL: readiness 503 | ≤ 10 s | api-1 4,1 s; api-2 6,8 s. Liveness vẫn 200 |
| Mỗi lần hỏi readiness khi DB chết | ≤ 5 s | 0,002 s (trả kết quả đã lưu) |
| MySQL chạy lại: tự sẵn sàng | ≤ 30 s | 0,8 s và 4,9 s sau khi MySQL lên, không khởi động lại BE |
| Dừng Redis | BE vẫn sẵn sàng, đếm dự phòng đúng chức năng | Cả 2 BE 200; dự phòng: rate limit 1, cache 20, thu hồi token 20 |
| Truy vấn DB do kiểm tra sức khoẻ, không tải | ≤ 30/phút | **24 `SELECT 1`/phút** cho 2 BE (đếm theo host trong `performance_schema`), cộng 36,8 ping kiểm kết nối của Hikari |
| C-1 pause / stop api-2 | Cảnh báo ≤ 30 s, đúng BE | 15,0 s / 14,3 s, nhãn `api-2:8081` |
| C-2 dừng MySQL | ≤ 30 s | 15,0 s |
| C-3 tỉ lệ 5xx > 1% | ≤ 30 s | 10,1 s sau lỗi 5xx đầu tiên |
| C-4 dừng Redis | ≤ 30 s | 9,0 s |
| Đi qua Nginx tới `/actuator/*` | 404 | 404 cả 3 đường dẫn; log và số đo không chứa email, JWT, mật khẩu |
| Mã tra cứu ở response 200/400/401/403/404/409/429 | Header = `requestId` trong body | Khớp 7/7; mã client tự gửi bị thay bằng mã Nginx sinh |
| Lần 20 request lỗi lấy ngẫu nhiên trong lượt tải | 1 dòng Nginx + log BE, 1 lệnh `grep` | **20/20** (lượt tải gửi 44.069 request, 11.024 lỗi 401/404) |

Hai lượt chạy trước để lại làm bằng chứng lần sửa: [`20261221T152459Z_obs`](../performance/results/20261221T152459Z_obs/REPORT.md)
(C-3 bật sau 35 s) và [`20261222T035458Z_obs`](../performance/results/20261222T035458Z_obs/REPORT.md) (C-3 bật sau 59,7 s); cách
sửa ở mục 5. Lúc chạy, code nằm trong working tree trên nền `e9ef911` (chưa commit), nên `summary.json` ghi commit đó;
sau đó code được commit nguyên vẹn thành 4 commit ở đầu file.

### 3.2 Test tự động

- `mvn -B verify`: 229 test unit + 2 test tích hợp xanh, 4 luật ArchUnit xanh. Test mới: `HealthProbeApiTest`,
  `ManagementPortTest`, `MetricsEndpointTest` (gửi đủ 200/404/409/401/429/503 rồi so số đo với số request),
  `RequestIdApiTest`, `ApiErrorRecorderTest`, `DatabaseReadinessProbeTest`, `CaffeineProductCacheMetricsTest`.
- Số chuỗi số đo không tăng theo id: gọi nhiều id khác nhau, chỉ có mẫu `/api/products/{id}`.
- Python: `scripts` 53 test, `performance.test_report` + `performance.test_obs_metrics` 11 test, `promtool check` cấu
  hình và 4 luật cảnh báo đều đạt.

### 3.3 Chi phí giám sát trên Kaggle (AC-14): không đạt ngưỡng CPU

Commit `aaa689d`, Kaggle CPU 4 luồng, API + MySQL + Locust cùng máy. Mỗi kịch bản chạy tắt → bật → tắt → bật. "Tắt" là
`APP_METRICS_ENABLED=false`; "bật" là có số đo và runner hỏi `/actuator/prometheus` mỗi 5 s như Prometheus. Ngưỡng: p95
tăng ≤ 5%, RPS giảm ≤ 5%, CPU BE tăng ≤ 5 điểm %.

**Kịch bản `obs`** (200 user, 90 s/pha, đọc + đặt hàng), lượt `20261222T063433Z`:

| Pha | Request | Lỗi | RPS | p95 ms | p99 ms | CPU BE ổn định (từ giây 20), % |
|---|---:|---:|---:|---:|---:|---:|
| tắt #1 | 8.479 | 0 | 94,9 | 110 | 150 | 161,8 |
| bật #1 | 8.503 | 0 | 95,1 | 120 | 200 | 175,2 |
| tắt #2 | 8.475 | 0 | 94,8 | 110 | 160 | 164,5 |
| bật #2 | 8.527 | 0 | 95,3 | 130 | 220 | 196,7 |

**Kịch bản `obs_hotspot`** (100 user cùng đặt 1 SKU, 60 s/pha), lượt `20261222T064618Z`:

| Pha | Request | Lỗi | RPS | p95 ms | CPU BE trung bình, % | Tồn kho |
|---|---:|---:|---:|---:|---:|---|
| tắt #1 | 2.040 | 0 | 34,5 | 3.300 | 115,1 | khớp |
| bật #1 | 2.220 | 0 | 37,5 | 3.000 | 119,5 | khớp |
| tắt #2 | 2.325 | 0 | 39,3 | 2.800 | 118,5 | khớp |
| bật #2 | 2.418 | 0 | 40,9 | 2.700 | 124,5 | khớp |

Đọc kết quả:

- **CPU (`obs`): không đạt, và đây là chi phí thật.** So "bật #1" với trung bình hai pha tắt hai bên nó: +12 điểm. Cặp
  #2: +32 điểm. Cả hai cặp vượt ngưỡng 5 điểm và cùng chiều. Quy ra khoảng 0,12–0,32 lõi ở 95 RPS, tức khoảng
  1,3–3,4 ms CPU cho mỗi request.
- **Không phải do hỏi số đo:** mỗi lần runner hỏi `/actuator/prometheus` mất trung vị 19–22 ms, 5 s một lần, chưa tới
  0,5% một lõi. Phần tốn nằm ở việc ghi số đo cho từng request (timer + histogram của `http.server.requests`, bộ đếm
  lỗi, Tomcat MBean...). **Chưa đo được thành phần nào gây ra**, xem mục 6.
- **p95 (`obs`):** tăng đúng một nấc làm tròn 10 ms của Locust (110 → 120/130). Theo từng API, trung bình thời gian
  đăng nhập (BCrypt, nặng CPU) tăng rõ nhất: tắt 122/113 ms, bật 135/141 ms. Phù hợp với việc tranh CPU.
- **RPS không phân biệt được gì:** Locust chạy số user cố định có thời gian nghỉ, nên RPS do số user quyết định
  (≈ 95 ở cả 4 pha), không phản ánh sức chịu của máy. Ngưỡng "thông lượng giảm ≤ 5%" vì thế đạt nhưng không có nghĩa.
- **Hotspot: không phân biệt được.** RPS tăng đều qua 4 pha bất kể bật hay tắt (34,5 → 40,9), p95 giảm đều; luồng này
  nghẽn ở khoá dòng SKU nóng (≈ 535 s chờ khoá mỗi pha, 0 deadlock), không ở CPU. CPU cặp #1 +4,4, cặp #2 +6,0 điểm:
  sát ngưỡng, nhỏ hơn độ trôi giữa các pha. Tồn kho khớp ở cả 4 pha (`tồn đầu − đã bán = tồn cuối = tổng movements`).
- **Điểm yếu của cách đo:** pha bật luôn chạy sau pha tắt, còn dữ liệu đơn tăng dần qua các pha (`GET /api/orders/me`
  chậm dần 14 → 23 → 28 → 35 ms trung bình, body to dần). Thiên lệch này làm pha bật trông tệ hơn, nhưng không giải
  thích hết phần CPU tăng (CPU hai pha tắt chỉ trôi 2,7 điểm). Pha tắt vẫn còn chi phí tạo Observation (chỉ meter bị
  tắt), nên con số trên là **cận dưới** của chi phí giám sát so với không có gì.

Kết luận: chấp nhận chi phí này cho Mức 1. Ở mức tải đang dùng (95 RPS trên 4 luồng, CPU BE ~160% khi tắt), BE còn dư
CPU; cái được là phát hiện sự cố trong 9–15 s thay vì không bao giờ. Khi cần đo hiệu năng thuần, tắt bằng
`APP_METRICS_ENABLED=false`, không cần build lại.

## 4. Đánh đổi

- **Readiness lưu sẵn kết quả:** phát hiện chậm thêm tối đa 1 chu kỳ (5 s), đổi lại mỗi lần hỏi không tốn truy vấn.
  Mỗi BE tốn thêm 1 kết nối DB cho probe (tổng 2, xa giới hạn 151).
- **Nginx không đọc readiness:** Nginx bản thường không có active health check, chỉ ngắt thụ động
  (`max_fails=3 fail_timeout=10s`, tính lỗi kết nối, timeout, 502/503/504). BE mất DB trả 500 `DATABASE_ERROR` nên
  Nginx vẫn gửi request vào. Lợi ích của readiness nằm ở **phát hiện và cảnh báo**, không phải tự loại BE.
- **CPU khi bật số đo:** +12–32 điểm % ở 95 RPS trên Kaggle (mục 3.3), vượt ngưỡng đặt ra.
- **Log tăng:** mỗi response lỗi thêm 1 dòng (4xx INFO, 5xx WARN). Pha tắt và bật trên Kaggle có cùng lượng log nên
  **chi phí log không được đo**. Có thể nâng logger `vn.edu.sales.api.errors` lên WARN khi chỉ đo tải.
- **Số chuỗi số đo:** histogram theo API × status × khoảng 50 bucket (5 ms – 10 s). Đã chặn bằng mẫu đường dẫn. Request
  bị filter chặn (401/403/429) có `uri="UNKNOWN"`, nên tỉ lệ lỗi theo API không tách được các lỗi này; số đếm theo
  `code` bù chỗ đó.
- **Stack giám sát chỉ cho Docker local:** Prometheus giữ 2 ngày, Grafana và Prometheus chỉ mở `127.0.0.1`, cảnh báo
  chỉ hiện trên giao diện, không gửi đi đâu. CI và `compose.yaml` mặc định không bật overlay.

## 5. Phát hiện thêm khi làm

- **Khi MySQL chết, request treo tới `connectionTimeout` 30 s của Hikari rồi mới trả 5xx** (Q12 fail fast chưa làm).
  Giám sát cho thấy rõ điều này. Hệ quả: dừng MySQL không tạo được tỉ lệ 5xx > 1% trong 1 phút. Client chỉ thấy khoảng
  10 lỗi 500, còn số request 200 trước sự cố trong cửa sổ 1 phút che lỗi đi, nên cảnh báo C-3 bật sau tới ~60 s.
  Vì vậy kiểm C-3 bằng cách chuyển MySQL sang `super_read_only` rồi gửi dồn `PUT /api/cart/items` (500 ngay, 2.924 lỗi),
  và ghi trường hợp dừng MySQL như một quan sát riêng.
- **Chuỗi `status="500"` chỉ sinh ra cùng lỗi đầu tiên**, nên `rate()` của Prometheus bỏ mất đợt lỗi đầu (lần chạy
  đầu C-3 bật sau 35 s). Sửa: C-3 đếm từ `store_api_errors_total`, chuỗi `DATABASE_ERROR/500` và `SERVICE_BUSY/503`
  được tạo sẵn ở 0 khi BE khởi động.
- **Đếm truy vấn bằng `Questions` của MySQL bị đếm lẫn** healthcheck Docker riêng của container MySQL (ra 72/phút, tưởng
  trượt ngưỡng 30). Đếm theo host của 2 BE trong `performance_schema` thì probe đúng 24/phút như thiết kế.
- **Context Spring mới trên H2 dùng chung tạo lại bảng**, làm mất khoá ngoại mà test cũ dựa vào (`OrderIdempotencyApiTest`
  đỏ khi chạy cả bộ). Các test mới dùng H2 riêng.

## 6. Chưa làm, việc tiếp theo

- **Tìm nguồn chi phí CPU** (mục 3.3): đo lại với histogram `http.server.requests` tắt, Tomcat MBean tắt, đổi thứ tự pha
  thành tắt → bật → bật → tắt để triệt độ trôi dữ liệu. Chưa làm vì gần buổi final.
- **Mức 2 chưa làm:** exporter MySQL/Redis/Nginx (O-10..O-12), cảnh báo sớm trước lỗi (`predict_linear`, AC-18/19),
  heartbeat job định kỳ (AC-20), số đo replica (AC-21, phụ thuộc PR L9 #13).
- **Q12 fail fast:** hạ `connectionTimeout` của Hikari để request thất bại nhanh khi DB chết (spec riêng).
- **Rate limit lấy IP từ giá trị đầu của `X-Forwarded-For`** (`AuthRateLimitFilter`): client tự gửi header là đổi được
  IP để né giới hạn. Ghi lại để làm spec throttling riêng, không sửa trong OBS-01.
- **Xung đột với PR L9 #13** (chưa merge): cùng sửa `application.yml`, `CaffeineProductCache`, `RedisProductCache`,
  `compose.yaml`, `.env.example`, `README.md`, CI, `performance/kaggle_run.py`. PR nào merge sau thì rebase.
- **`compose.yaml` do Hiếu giữ:** OBS-01 chỉ đổi dòng healthcheck sang readiness; báo trong PR.

## 7. Tài liệu và kết quả

- Kết quả gây lỗi: [`performance/results/20261222T042558Z_obs/REPORT.md`](../performance/results/20261222T042558Z_obs/REPORT.md).
- Kết quả Kaggle (lượt `20261222T063433Z` và `20261222T064618Z`: `OBS_REPORT.md`, CSV Locust, CPU, chuỗi số đo, log):
  **không commit** để repo nhẹ; Sơn giữ bản nén, cần thì xin. Chạy lại được bằng notebook
  `performance/kaggle_load_test.ipynb` với `REF = aaa689d`, `SCENARIO = 'obs'` / `'obs_hotspot'`.
- Cách bật giám sát, tra log theo mã: `README.md`, mục "Giám sát (OBS-01)".
- Cấu hình: `compose.monitoring.yaml`, `docker/monitoring/` (Prometheus, luật cảnh báo, dashboard Grafana), `docker/nginx.conf`.
- Script: `scripts/verify_observability.py`, `performance/obs_metrics.py`, `performance/obs_report.py`.
- Pattern: Health Endpoint Monitoring, Gateway Routing (slide môn); tactic Monitor, Ping/echo, Exception, Time stamp,
  Limit Exposure (Bass, *Software Architecture in Practice*).
