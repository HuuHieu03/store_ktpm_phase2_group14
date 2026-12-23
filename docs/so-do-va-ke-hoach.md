# Bộ số đo và kế hoạch chốt Phase 2

Ngày 23/12/2026. Áp cho `main` tại `1c23515`, đã gồm giám sát OBS-01 (PR #21), Flash Sale (PR #23) và
giới hạn chờ MySQL INFRA-01 (PR #24).
Các ngưỡng là **đề xuất, nhóm chưa chốt**.

## 1. Nguyên tắc chọn số đo

Giữ một số đo khi nó trả lời được một trong ba câu hỏi, và không có số đo khác trả lời thay:

1. Khách có bị ảnh hưởng không? (nhìn đầu tiên)
2. Phần nào của hệ thống gây ra? (nhìn khi câu 1 có vấn đề)
3. Thay đổi vừa làm tốt lên hay xấu đi? (đo tải trước/sau)

## 2. Sáu chỉ số đánh giá hệ thống

| Mã | Chỉ số | Ngưỡng đề xuất | Đo gần nhất |
|---|---|---|---|
| M1 | Availability: % request thành công (không lỗi 5xx, không timeout) | ≥ 99% ở 300 user, kể cả khi tắt một backend | 100% tới 400 user, 99,95% ở 500 user (10/12, 1 backend); 100% khi tắt một backend (13/12) |
| M2 | p95 theo nhóm API ở 300 user | Xem sản phẩm và đơn của tôi ≤ 100 ms; đặt hàng ≤ 200 ms; đăng nhập ≤ 500 ms | 8 ms và 15 ms; 47 ms; 240 ms (10/12) |
| M3 | Sức chứa: số user lớn nhất vẫn đạt M1 và M2 | ≥ 300 user | 400 user (10/12, 1 backend); chưa đo trên bản gộp |
| M4 | Thông lượng một SKU nóng | ≥ 45 đơn/s | 37,8 đến 40,1 đơn/s ở 100 user (22/12); 22/11 là 46,9 |
| M5 | Đúng dữ liệu: bán vượt tồn, đơn trùng, lệch kho, đơn đã báo thành công bị mất khi chuyển DB (RPO) | Bằng 0 | 0 (22/11, 08/12, 15/12) |
| M6 | Thời gian phục hồi khi có sự cố (mục 2.1) | Phát hiện ≤ 30 s, phục hồi ≤ 30 s | Đạt ở mọi sự cố đã đo |

M1, M2 và M6 xem được cả khi vận hành lẫn khi đo. M3 đến M5 chỉ đo bằng kịch bản.

M4 cần xem lại: 22/11 đạt ở 100 và 200 user (46,9 và 48,5 đơn/s), nhưng bốn pha ngày 22/12 chỉ còn 37,8 đến 40,1 ở
100 user. Chưa rõ do máy Kaggle hay do mỗi đơn ghi thêm dữ liệu (khóa chống trùng, lịch sử trạng thái). Đo lại ở mục 6.

### 2.1 Phục hồi theo từng sự cố (M6)

- **Phát hiện:** từ lúc gây lỗi tới lúc cảnh báo bật.
- **Khách bị gián đoạn:** khoảng thời gian khách không dùng được dịch vụ.
- **Phục hồi:** tới lúc phần bị hỏng làm việc lại bình thường.

| Sự cố | Phát hiện | Khách bị gián đoạn | Phục hồi | Nguồn |
|---|---:|---:|---:|---|
| Mất 1 trong 2 backend | 14,3 s | 0 s | 12,5 s | Cảnh báo 22/12, còn lại 13/12 |
| Chỉ có 1 backend và backend đó chết (đối chứng) | – | 26,3 s | 12,2 s | 13/12 |
| MySQL dừng rồi bật lại | 9,4 s | Chưa đo | Sẵn sàng lại sau tối đa 2,8 s kể từ khi MySQL chạy | 22/12 |
| Mất hẳn MySQL chính, chuyển sang replica (làm tay) | Chưa đo | 26 s | 26 s, trong đó 25,5 s là khởi động lại API | 15/12 |
| Redis dừng | 9,2 s | 0 s, nhưng đăng xuất có thể không có hiệu lực | Circuit breaker đóng lại sau khoảng 15 s | Cảnh báo 22/12, còn lại 22/12 trên máy cá nhân |
| Quá tải, rồi hạ về 300 user | – | – | Chưa đo (`recover_300`, LOAD-05) | – |

Số 13/12 và 15/12 đo trước khi gộp code, cần chạy lại ở việc A4.

### 2.2 Uptime và những chỉ số tương tự: lấy cái nào

| Chỉ số | Kết luận | Lý do |
|---|---|---|
| Availability | **Lấy, là M1** | Thay cho "tỉ lệ lỗi 5xx": cùng dữ liệu, để cả hai là thừa |
| Uptime | **Lấy, đặt trên dashboard** | % thời gian có ít nhất một backend sẵn sàng. Không đặt ngưỡng: hệ thống chỉ bật khi đo và demo, Prometheus giữ 2 ngày, nên không có cơ sở để nói "99,9%" |
| Thời gian phục hồi (RTO), thời gian phát hiện | **Lấy, là M6** | Chứng minh trực tiếp nhân bản backend, circuit breaker và chuyển DB có tác dụng |
| Dữ liệu mất khi sự cố (RPO) | **Lấy, gộp vào M5** | Cùng câu hỏi "dữ liệu có đúng không" |
| MTBF, MTTR | **Không lấy** | Là trung bình của nhiều sự cố thật trong thời gian dài. Lỗi do nhóm chủ động gây ra thì khoảng cách giữa hai lần không có ý nghĩa; M6 thay cho MTTR |

Uptime và availability khác nhau: tắt một trong hai backend thì uptime vẫn 100%, còn availability cho biết có request nào
bị lỗi trong lúc chuyển hay không.

## 3. Bộ số đo hiện có: thừa và thiếu

### 3.1 Khi đo tải (Locust)

| Số đo | Kết luận | Lý do |
|---|---|---|
| p95 theo từng API, tỉ lệ lỗi, kiểm tồn kho | Giữ | Trả lời trực tiếp M1, M2, M5 |
| CPU backend, deadlock | Giữ | Đủ để giải thích nghẽn ở đâu |
| p95 gộp mọi API | **Bỏ khỏi kết luận** | Gây hiểu nhầm. Ở 500 user, p95 gộp tăng 730 lên 1.100 ms trong khi danh sách sản phẩm giảm 550 còn 27 ms; phần tăng là do đăng nhập |
| RPS ở kịch bản `stress` | **Bỏ khỏi kết luận** | Mỗi user nghỉ 1–3 s nên RPS do số user quyết định. Ở 300 user: 142,1 trước và 142,9 sau, dù p95 đơn của tôi giảm 78 còn 27 ms. Thay bằng M3 |
| p50, p99 | Giữ trong dữ liệu thô | Không đưa vào bảng chính |
| HTML và CSV của từng pha | Không commit | Một lượt nặng khoảng 18 MB. Giữ `REPORT.md`, `summary.csv`, `metadata.json`; phần còn lại nén để riêng |

### 3.2 Khi vận hành (Prometheus và Grafana)

Hiện có 21 biểu đồ, 4 cảnh báo. Một backend xuất 1.402 chuỗi dữ liệu, trong đó 1.026 chuỗi là biểu đồ phân bố độ trễ.

**Thừa:** `store_db_reachable` gần trùng `store_readiness`; tỉ lệ 4xx trùng với "lỗi theo code"; thời gian chờ kết nối
trùng với số request đang chờ kết nối; thời gian chạy job và thời gian chờ bulkhead hiếm khi giúp quyết định gì.

**Thiếu:**

| Thiếu | Hậu quả |
|---|---|
| Lỗi 500 ngoài dự kiến không vào `store_api_errors_total`, mà cảnh báo 5xx lại đếm từ đó | Lỗi do bug có thể không kích hoạt cảnh báo. Đã thấy cùng kiểu với lỗi 405: có trong số request, không có trong số lỗi |
| Cảnh báo độ trễ và hết kết nối DB | Hệ thống chậm dần mà không ai biết |
| Mức tải tối thiểu cho cảnh báo 5xx | Lúc vắng khách, 1 lỗi trên 50 request cũng báo động |
| Độ trễ replica (khi bật L9) | Không biết danh mục đang đọc từ server nào, cũ bao lâu |

## 4. Bộ gọn đề xuất

### 4.1 Màn hình chính: 10 biểu đồ, theo thứ tự nhìn

| # | Biểu đồ | Nguồn (Prometheus) | Dấu hiệu xấu |
|---|---|---|---|
| 1 | Cảnh báo đang bật | `ALERTS{alertstate="firing"}` | Có dòng bất kỳ |
| 2 | Backend sẵn sàng, kèm uptime trong khoảng đang xem | `up`, `store_readiness` | Về 0; uptime dưới 100% |
| 3 | Availability | `http_server_requests_seconds_count` | Dưới 99% |
| 4 | p95 theo nhóm: xem, đặt hàng, đăng nhập | `http_server_requests_seconds_bucket` | Vượt M2 |
| 5 | Request/giây theo backend | `http_server_requests_seconds_count` | Lệch hẳn giữa 2 backend |
| 6 | Đơn tạo mới và đơn gửi lại mỗi phút | `store_orders_placed_total` | Về 0 khi vẫn có khách |
| 7 | Lỗi theo code | `store_api_errors_total` | Một code tăng vọt |
| 8 | Kết nối DB: đang chờ, quá hạn | `hikaricp_connections_pending`, `_timeout_total` | Trên 0 kéo dài |
| 9 | CPU và heap (%) | `process_cpu_usage`, `jvm_memory_used_bytes` / `_max_bytes` | Trên 80% kéo dài |
| 10 | Redis chạy dự phòng theo chức năng | `store_redis_fallback_total` | Trên 0 |

Biểu đồ 1–6 trả lời "khách có bị ảnh hưởng không". Biểu đồ 7–10 trả lời "do đâu".

Công thức cho biểu đồ 2 và 3 (chưa thử trên Prometheus, kiểm khi làm B2):

```promql
# Uptime: % thời gian có ít nhất một backend sẵn sàng. Mất hết backend thì tính là 0.
100 * avg_over_time((max(store_readiness{job="api"}) or vector(0))[$__range:15s])

# Availability: % request không lỗi 5xx
100 * (1 - (sum(increase(http_server_requests_seconds_count{job="api",status=~"5..",uri!~"/actuator.*"}[$__range])) or vector(0))
         / sum(increase(http_server_requests_seconds_count{job="api",uri!~"/actuator.*"}[$__range])))
```

Hai công thức này đo từ phía backend, nên không thấy lúc Nginx chết hoặc request không tới được backend. Khi diễn tập sự cố,
lấy availability từ phía khách (Locust hoặc script kiểm).

### 4.2 Phần "Điều tra", mặc định thu gọn: 6 biểu đồ

Tỉ lệ trúng cache, p99 theo API, thời gian GC, bulkhead từ chối, transaction quá hạn, lần chạy job.
Thêm độ trễ replica khi bật L9.

Bỏ hẳn 4 biểu đồ: chờ lấy kết nối, chờ bulkhead, thời gian chạy job, thread Tomcat.

### 4.3 Sáu cảnh báo

| Cảnh báo | Điều kiện | Mức |
|---|---|---|
| Backend mất liên lạc | `up == 0` trong 10 s (đã có) | Nghiêm trọng |
| Backend chưa sẵn sàng | `store_readiness == 0` trong 5 s (đã có) | Nghiêm trọng |
| Thu hồi token không có Redis | Dự phòng `token_revocation` tăng (đã có) | Nghiêm trọng |
| 5xx cao | Trên 1% trong 1 phút **và** ít nhất 1 request/s (sửa) | Cảnh báo |
| Xem sản phẩm chậm | p95 trên 100 ms trong 5 phút (mới) | Cảnh báo |
| Hết kết nối DB | Có request chờ kết nối liên tục 30 s (mới) | Cảnh báo |

### 4.4 Cấu hình xuất số đo

Chỉ xuất những nhóm dùng tới, và thay biểu đồ phân bố khoảng 50 mốc bằng 7 mốc khớp ngưỡng:

```yaml
server.tomcat.mbeanregistry.enabled: false
management:
  metrics:
    enable:
      all: false
      http.server.requests: true
      hikaricp.connections: true
      process.cpu.usage: true
      jvm.memory: true
      jvm.gc.pause: true
      cache.gets: true
      tasks.scheduled.execution: true
      store: true
    distribution:
      percentiles-histogram:
        "[http.server.requests]": false
      slo:
        "[http.server.requests]": 50ms,100ms,250ms,500ms,1s,2s,5s
```

Đã chạy thử với cùng lượng request trên một backend (H2):

| | Hiện tại | Bản gọn |
|---|---:|---:|
| Chuỗi dữ liệu | 1.402 | 296 |
| Nhóm số đo | 104 | 36 |
| Dung lượng mỗi lần đọc | 227 KB | 45 KB |

**Chưa kết luận được về CPU.** Đo trên máy cá nhân bị nhiễu: 0,30–0,69 ms mỗi request (hiện tại), 0,34–0,92 (bản gọn),
0,30–0,49 (tắt số đo). ADR OBS-01 ghi giám sát làm CPU backend tăng 12–32 điểm %, vượt ngưỡng 5. Cần đo lại trên Kaggle
ở lượt đo cuối (mục 6) để biết bản gọn có đưa về dưới ngưỡng không.

Đánh đổi: p95 tính từ 7 mốc thô hơn, nhưng "bao nhiêu % request dưới 100 ms" thì chính xác.
`APP_METRICS_ENABLED` phải áp cho từng nhóm trong danh sách để vẫn tắt được toàn bộ.

## 5. Việc đã xong và việc còn lại

Nguyên tắc: không thêm design pattern chỉ để có. Một việc được làm khi nó sửa một lỗ hổng đã kiểm chứng, hoặc cần để chứng
minh một chỉ số ở mục 2.

### 5.1 Theo thuộc tính chất lượng, xếp theo mức ưu tiên

| Ưu tiên | Thuộc tính | Vì sao quan trọng với cửa hàng | Đã xong | Còn lại |
|---|---|---|---|---|
| 1. Bắt buộc | Đúng dữ liệu (kho, tiền, đơn) | Bán vượt tồn hoặc trùng đơn là mất tiền thật | Trừ kho nguyên tử, chống trùng đơn, vòng đời và lịch sử đơn, khóa phiên bản khi admin sửa, cập nhật giỏ nguyên tử, kiểm lại giá Flash Sale | A2 |
| 2. Bắt buộc | Sẵn sàng và phục hồi | Hệ thống ngừng là ngừng bán | 2 backend sau Nginx, circuit breaker Redis, replica, backup, chuyển DB làm tay, kiểm tra sẵn sàng, 4 cảnh báo | A1, A4 |
| 3. Bắt buộc | Hiệu năng | Xem và tìm sản phẩm chiếm 75% tải | Cache sản phẩm, giới hạn BCrypt đồng thời, bỏ N+1 và thêm index tìm đơn | B1, B2, A5 |
| 4. Bắt buộc ở mức cơ bản | Bảo mật tài khoản | Lộ tài khoản, dò mật khẩu | JWT thu hồi được, giới hạn đăng nhập dùng chung 2 backend, phân quyền admin | A3, B3 |
| 5. Đủ dùng | Theo dõi vận hành, dễ sửa | Phục vụ bốn mục trên | Prometheus, Grafana, mã tra cứu request, kiến trúc hexagonal có ArchUnit kiểm | B2 |

### 5.2 Nhóm A: phải xong trước khi nộp, theo thứ tự

| Mã | Việc | Người | Xong khi |
|---|---|---|---|
| A0 | Chốt 6 chỉ số và ngưỡng ở mục 2 (kịch bản `stress_1000` đã merge, PR #25) | Cả nhóm, Hiếu | Ngưỡng ghi vào `performance/README.md` |
| A1 | **Xong 23/12.** Mất MySQL thì báo lỗi nhanh (PR #24) | Sơn | Lượt đọc sản phẩm chậm nhất khi tắt MySQL: 60 s còn 4,2 s |
| A2 | **Xong code, chờ merge** (nhánh `fix/purchase-limits-client-ip`). Giới hạn đơn PENDING và suất Flash Sale mỗi khách, bật tự hủy đơn quá hạn, giới hạn 50 loại trong giỏ | Hiếu | CART-02, ORDER-06, STATUS-04 đạt; một khách không giữ hết suất Flash Sale |
| A3 | **Xong code, cùng nhánh A2.** Lấy IP thật từ Nginx cho giới hạn đăng nhập; giới hạn cả API đổi mật khẩu | Hiếu | RATE-02, RATE-03 đạt |
| A4 | Ngừng thêm tính năng; chạy mục 7 của kịch bản trên Docker | Hiếu, Sơn | Không còn dòng "Chưa chạy" ở mục 7; bảng 2.1 đo lại đủ |
| A5 | Đo tải bản cuối và so với baseline (mục 6) | Hiếu | Bảng mục 6 đủ số |
| A6 | README, đặc tả, sheet tiến độ, ADR Flash Sale, báo cáo | Duy | Tài liệu khớp với commit nộp |

### 5.3 Nhóm B: nên làm nếu còn thời gian, phải xong trước A4

| Mã | Việc | Người | Lý do |
|---|---|---|---|
| B1 | Cache danh sách Flash Sale (dùng lại cache sẵn có, 5–10 s) | Duy | Trình duyệt hỏi lại mỗi 15 s, lần nào cũng đọc DB |
| B2 | Rút gọn số đo theo mục 4; đếm cả lỗi 500 ngoài dự kiến | Sơn | Giám sát đang tốn thêm 12–32 điểm % CPU, ảnh hưởng thẳng tới lượt đo cuối |
| B3 | Thu hồi token không phụ thuộc Redis (migration V7) | Đăng | Chỉ hở khi Redis chết đúng lúc khách đăng xuất; token tự hết hạn sau 15 phút |

Việc nào trong nhóm B không kịp thì ghi vào "hạn chế đã biết" trong báo cáo.

### 5.4 Không làm trong Phase 2

Hàng đợi đặt hàng, Strategy cho giá, refresh token, tự động chuyển DB, chống cache stampede, tách `OrderService` (ARCH-02).
Chưa có số đo nào cho thấy cần, và sửa luồng đặt hàng lúc sắp nộp thì rủi ro hơn lợi ích.

## 6. Đo lại và so sánh từ baseline

### 6.1 Số đã có (kịch bản `stress`, Kaggle 4 luồng, 1 backend)

| Mốc | Commit | Có gì thêm | p95 danh sách sản phẩm | p95 đơn của tôi | p95 đặt hàng | p95 đăng nhập | Sức chứa |
|---|---|---|---:|---:|---:|---:|---:|
| 0. Baseline | `60864d7` (16/11) | Code Phase 1, chưa cải tiến | 150 ms | 180 ms | 190 ms | 540 ms | 300 user |
| 1 | `88c1262` (26/11) | Cache sản phẩm, giới hạn BCrypt, trừ kho nguyên tử | 14 ms | 42 ms | 55 ms | 500 ms | 400 user |
| 2 | `68f47bc` (10/12) | Chống trùng đơn, tối ưu tìm đơn, thu hồi token | 12 ms | 24 ms | 60 ms | 410 ms | 400 user |
| 3. Bản cuối | Chưa có | Flash Sale, giám sát, circuit breaker, các việc nhóm A | – | – | – | – | – |

Các cột p95 lấy ở 400 user, mức mà baseline bắt đầu vượt ngưỡng. Sức chứa tính theo M1 và M2.

### 6.2 Các lượt cần chạy, đều trên commit cuối trừ lượt 1

| Lượt | Kịch bản | So với | Trả lời |
|---|---|---|---|
| 1 | `stress` tại `98a9ba9` (cùng mã ứng dụng với `60864d7`, có sẵn thang tải tới 500 user) | Chính lượt 16/11 | Máy Kaggle hôm nay có cho cùng kết quả không. Lệch nhiều thì phải chạy lại cả mốc 1 và 2 |
| 2 | `stress` | Mốc 0, 1, 2 | M1, M2 |
| 3 | `stress_1000` | – | M3, và có tự hồi phục sau quá tải không |
| 4 | `hotspot` | 22/11 | M4, M5: có thật sự giảm từ khoảng 47 xuống 38–40 đơn/s không |
| 5 | `retry` | 08/12 | M5: đơn trùng |
| 6 | `soak` (300 user, 30 phút) | – | Bộ nhớ, độ trễ có tăng dần không |
| 7 | Diễn tập sự cố trên Docker (A4) | 13/12, 15/12, 22/12 | M6 |

Quy tắc để so sánh được:

- Mỗi lượt một session Kaggle mới, cùng loại máy CPU, không đổi kịch bản giữa các mốc.
- Lượt `hotspot` là chỗ dễ dao động: chênh dưới 10% coi như không đổi, trên 10% thì chạy lại lần hai trước khi kết luận.
- Kaggle chỉ đo 1 backend, không có Redis. Lợi ích của 2 backend là tính sẵn sàng (M6), không được ghi thành tăng sức chứa.
- Sau lượt 2 mà còn sửa code trong `src/main` thì phải đo lại từ lượt 2.

Các mã RATE, REDIS, DB, CART, ORDER, STATUS nằm trong [kich-ban-kiem-thu.md](kich-ban-kiem-thu.md).
DB-01 giờ kiểm ở `/actuator/health/readiness` (đã có trong `main`), vì `/api/health` vẫn luôn trả `UP`.
