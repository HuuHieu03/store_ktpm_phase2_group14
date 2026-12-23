# Bộ số đo và cách đo so sánh

Ngày 23/12/2026. Áp cho `main` tại `1c23515`, đã gồm giám sát OBS-01 (PR #21), Flash Sale (PR #23) và
giới hạn chờ MySQL INFRA-01 (PR #24).
Các ngưỡng là **đề xuất, nhóm chưa chốt**.

Yêu cầu, thuộc tính chất lượng, bảy chỉ số M1–M7, màn hình giám sát và cảnh báo nằm ở
[yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md). Kế hoạch nằm ở [ke-hoach.md](ke-hoach.md). File này chỉ giữ phần rà bộ số đo cũ và cách đo so sánh, nên bắt đầu
từ mục 3.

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

**Đã xử lý 23/12 ở bước 9b.** Trước đó có 21 biểu đồ, 4 cảnh báo; một backend xuất 1.402 chuỗi dữ liệu, trong đó 1.026 chuỗi là biểu đồ phân bố độ trễ.

**Thừa:** `store_db_reachable` gần trùng `store_readiness`; tỉ lệ 4xx trùng với "lỗi theo code"; thời gian chờ kết nối
trùng với số request đang chờ kết nối; thời gian chạy job và thời gian chờ bulkhead hiếm khi giúp quyết định gì.

**Thiếu:**

| Thiếu | Hậu quả |
|---|---|
| Lỗi 500 ngoài dự kiến không vào `store_api_errors_total`, mà cảnh báo 5xx lại đếm từ đó | Lỗi do bug có thể không kích hoạt cảnh báo. Đã thấy cùng kiểu với lỗi 405: có trong số request, không có trong số lỗi |
| Cảnh báo độ trễ và hết kết nối DB | Hệ thống chậm dần mà không ai biết |
| Mức tải tối thiểu cho cảnh báo 5xx | Lúc vắng khách, 1 lỗi trên 50 request cũng báo động |
| Độ trễ replica (khi bật L9) | Không biết danh mục đang đọc từ server nào, cũ bao lâu |

## 4. Bộ gọn (đã áp dụng 23/12)

Màn hình chính, phần điều tra và cảnh báo: mục 5 của [yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md).

Bỏ hẳn 4 biểu đồ: chờ lấy kết nối, chờ bulkhead, thời gian chạy job, thread Tomcat.

### 4.1 Cấu hình xuất số đo

Chỉ xuất những nhóm dùng tới, và thay biểu đồ phân bố khoảng 50 mốc bằng 7 mốc khớp ngưỡng:

```yaml
server.tomcat.mbeanregistry.enabled: false
management:
  metrics:
    enable:
      all: false
      http.server.requests: ${APP_METRICS_ENABLED:true}
      hikaricp.connections: ${APP_METRICS_ENABLED:true}
      process.cpu.usage: ${APP_METRICS_ENABLED:true}
      jvm.memory: ${APP_METRICS_ENABLED:true}
      jvm.gc.pause: ${APP_METRICS_ENABLED:true}
      cache.gets: ${APP_METRICS_ENABLED:true}
      tasks.scheduled.execution: ${APP_METRICS_ENABLED:true}
      store: ${APP_METRICS_ENABLED:true}
    distribution:
      percentiles-histogram:
        "[http.server.requests]": false
      slo:
        "[http.server.requests]": 50ms,100ms,200ms,500ms,1s,2s,5s
```

Mốc 250 ms trong đề xuất đổi thành 200 ms để trùng ngưỡng đặt hàng của M2.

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

Đã chuyển sang [ke-hoach.md](ke-hoach.md). Mã A0–A6, B1–B3 dùng ở đây được đối chiếu trong cột "Mã cũ" của bảng tổng quan.

## 6. Đo lại và so sánh từ baseline

### 6.1 Số đã có (kịch bản `stress`, Kaggle 4 luồng, 1 backend)

| Mốc | Commit | Có gì thêm | p95 danh sách sản phẩm | p95 đơn của tôi | p95 đặt hàng | p95 đăng nhập | Sức chứa |
|---|---|---|---:|---:|---:|---:|---:|
| 0. Baseline | `60864d7` (16/11) | Code Phase 1, chưa cải tiến | 150 ms | 180 ms | 190 ms | 540 ms | 300 user |
| 1 | `88c1262` (26/11) | Cache sản phẩm, giới hạn BCrypt, trừ kho nguyên tử | 14 ms | 42 ms | 55 ms | 500 ms | 400 user |
| 2 | `68f47bc` (10/12) | Chống trùng đơn, tối ưu tìm đơn, thu hồi token | 12 ms | 24 ms | 60 ms | 410 ms | 400 user |
| 0. Baseline đo lại | `98a9ba9` (23/12) | Cùng mã ứng dụng với mốc 0 | 190 ms | 250 ms | 230 ms | 630 ms | 300 user |
| 3. Bản cuối | `20b19d7` (23/12) | Flash Sale, giám sát, circuit breaker, các việc nhóm A | 56 ms | 69 ms | 150 ms | 2.100 ms | 300 user |

Các cột p95 lấy ở 400 user, mức mà baseline bắt đầu vượt ngưỡng. Sức chứa tính theo M1 và M2.
Mỗi dòng là một máy Kaggle khác nhau; máy đo bản cuối chậm hơn máy đo lại baseline. So chính xác từng cải tiến: [REPORT.md](../performance/REPORT.md).

### 6.2 Các lượt cần chạy, đều trên commit cuối trừ lượt 1

| Lượt | Kịch bản | So với | Trả lời |
|---|---|---|---|
| 1 | `stress` tại `98a9ba9` (cùng mã ứng dụng với `60864d7`, có sẵn thang tải tới 500 user) | Chính lượt 16/11 | Máy Kaggle hôm nay có cho cùng kết quả không. Lệch nhiều thì phải chạy lại cả mốc 1 và 2 |
| 2 | `stress` | Mốc 0, 1, 2 | M1, M2 |
| 3 | `stress_1000` | – | M3, và có tự hồi phục sau quá tải không |
| 4 | `hotspot` | 22/11 | M4, M5: 0 sai lệch; có thật sự giảm từ khoảng 47 xuống 38–40 đơn/s không |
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
