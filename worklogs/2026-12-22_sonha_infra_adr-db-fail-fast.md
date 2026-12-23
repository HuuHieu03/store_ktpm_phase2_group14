---
worklog_id: "WL-20261222-SONHA-002"
title: "ADR INFRA-01: Báo lỗi sớm khi MySQL chết hoặc treo"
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
  issue: "INFRA-01 (Q12 fail fast trong kiến trúc đích)"
  branch: "feat/infra-01-db-fail-fast"
  commits:
    - "40b3d54"
    - "049271f"
    - "093020d"
    - "38ef081"
    - "3da9d5c"
    - "34a880d"
    - "951a348"
tags:
  - "adr"
  - "fail-fast"
  - "timeout"
  - "availability"
  - "hikaricp"
---

# ADR INFRA-01: Báo lỗi sớm khi MySQL chết hoặc treo

**Trạng thái quyết định:** Chấp nhận. Thay đổi hạn ghi đơn 10 s của
[ADR Idempotency-Key](2026-12-08_sonha_db_adr-idempotency-key.md) và
[ADR trạng thái đơn](2026-12-11_sonha_db_adr-order-status.md) thành **5 s**.

## 1. Vấn đề

ADR OBS-01 ghi nhận: MySQL chết thì request treo rất lâu rồi mới báo lỗi. Nguyên nhân là hệ thống chờ gần như không giới hạn:

- Pool HikariCP cho mỗi request chờ kết nối tới 30 s (mặc định của thư viện).
- Driver MySQL không giới hạn thời gian mở kết nối và chờ trả lời. MySQL treo giữa câu SQL thì request không có điểm dừng.
- Giao diện web bỏ cuộc sau 20 s, Nginx sau 30 s, nên khách không nhận được câu trả lời của BE.
- Request treo giữ hết thread, kéo theo cả API không cần DB: `/api/health` lỗi 40/60 lần khi MySQL chết.

## 2. Quyết định

Pattern **Fail fast**; tactic Bass *Bound queue sizes* (hàng chờ của pool) và *Bound execution times*. Bốn giới hạn, đều đổi được
bằng biến môi trường:

| Giới hạn | Trước | Sau | Biến |
|---|---:|---:|---|
| Chờ lấy kết nối từ pool | 30 s | **3 s** | `DB_POOL_WAIT_MS` |
| Mở kết nối mới | không giới hạn | **2 s** | `DB_CONNECT_TIMEOUT_MS` |
| Chờ MySQL trả lời một câu SQL | không giới hạn | **10 s** | `DB_SOCKET_TIMEOUT_MS` |
| Một lần ghi đơn (đặt, huỷ, đổi trạng thái) | 10 s | **5 s** | `ORDER_PLACEMENT_TIMEOUT` |

Thứ tự phải giữ: mở kết nối < chờ pool; hạn ghi đơn < chờ trả lời; chờ pool + ghi đơn + chờ trả lời = 18 s < 20 s của giao diện web.
`DatabaseTimeoutConfigTest` canh các điều kiện này.

Flyway dùng kết nối riêng, không qua pool. Nếu không, migration dài hơn giới hạn chờ trả lời sẽ bị cắt giữa chừng và BE không khởi
động được (đã gặp khi chạy thử).

Mã lỗi giữ nguyên: ghi đơn trả 503 `SERVICE_BUSY` + `Retry-After`, còn lại 500 `DATABASE_ERROR`. Hexagonal không đổi, phần lớn là
cấu hình.

| Phương án | Vì sao không chọn |
|---|---|
| Chờ pool 5 s thay vì 3 s | Xem mục 3.2. 5 s ít từ chối hơn khi tranh một SKU, nhưng mọi request chờ lâu hơn khi MySQL chết. Quy tắc chốt trước khi đo chọn 3 s |
| Circuit breaker cho DB | Phải bọc mọi truy vấn và phân biệt lỗi DB với lỗi nghiệp vụ. Fail fast đã giữ `/api/health` ổn định nên chưa cần |
| Chỉ dùng query timeout của JDBC | Để huỷ câu SQL, driver phải mở kết nối khác tới chính MySQL đang treo |
| `queryTimeoutKillsConnection` của driver | Đã thử: đơn vẫn chờ tới 25 s, và chờ khoá dòng trả 500 thay vì 503 |
| Đổi lỗi đọc từ 500 sang 503 | Nginx thử lại 503 ở BE kia và ngắt BE sau 3 lỗi. MySQL chết thì cả 2 BE cùng 503, có thể bị ngắt cùng lúc |

## 3. Kiểm chứng

### 3.1 Tắt và treo MySQL thật (Docker, 2 BE + Nginx)

Lượt [`20261222T154038Z_db_timeouts`](../performance/results/20261222T154038Z_db_timeouts/REPORT.md), commit `34a880d`: 5/5 bước đạt.
"Trước" là cùng code, đặt lại giới hạn cũ.

| Kiểm | Yêu cầu | Trước | Sau |
|---|---|---|---|
| Tắt MySQL, 40 lượt đọc/s trong 60 s | ≤ 5 s | p50 30,0 s; lâu nhất 60,0 s; 502/504 | p50 3,0 s; lâu nhất **4,2 s**; 500 |
| Tắt MySQL, đặt hàng | ≤ 5 s, 503 | 30,0 s; 502/504 | lâu nhất **3,7 s**; 60/60 là 503 |
| `/api/health` khi MySQL chết | 200, p95 ≤ 1 s | 20/60 lần 200 | **60/60 lần 200**, p95 19 ms |
| Treo MySQL (`docker pause`) | Mọi request ≤ 20 s | không đo | đọc 10,0 s; đơn đang ghi **15,2 s** |
| MySQL chạy lại | Cả 2 BE phục vụ ≤ 30 s | 12,3 s | 5,9 s (tắt); 0,3 s (treo) |
| Treo 20 lần lúc ghi đơn, gửi lại cùng key | 1 key = 1 đơn | không đo | **320 key, 320 đơn**, kho khớp |
| Chờ khoá dòng quá hạn | 503, rollback | không đo | 503 sau 5,0 s, kho không đổi |
| Migration 20 s | Chạy hết | không đo | 20,0 s, BE khởi động bình thường |

Trong 20 lần treo có **4 đơn đã lưu nhưng khách nhận lỗi**: lệnh COMMIT đã tới MySQL nhưng câu trả lời không về kịp. Không giới hạn thời gian nào
tránh được việc này. Gửi lại cùng `Idempotency-Key` thì nhận đúng đơn cũ.

### 3.2 Vì sao 3 s chứ không phải 5 s

Kaggle `db_wait`, lượt [`20261222T141020Z_db_wait`](../performance/results/20261222T141020Z_db_wait/REPORT.md), 1 BE, mọi khách mua chung một
SKU và không nghỉ. Lúc này mới đổi mỗi giới hạn chờ pool:

| Khách | Chờ pool | Đơn bị từ chối (503) | Đơn/giây | p95 |
|---:|---:|---:|---:|---:|
| 100 | 30 s | 0% / 0% | 33,1 / 33,1 | 3,4 / 3,3 s |
| 100 | 3 s | 5,22% / 1,47% | 29,5 / 32,2 | 3,4 / 3,3 s |
| 100 | 5 s | 0% / 0% | 29,9 / 30,6 | 4,2 / 3,7 s |
| 200 | 30 s | 0% | 30,2 | 8,3 s |
| 200 | 3 s | 53,33% | 28,6 | 3,4 s |
| 200 | 5 s | 14,68% | 32,9 | 5,4 s |

Quy tắc chốt trước khi đo: chọn 3 s, trừ khi ở 100 khách nó từ chối trên 5% và 5 s từ chối dưới 1%. Trung bình là 3,34% nên chọn 3 s.
Hai lượt 3 s nằm hai phía mốc 5%, nên kết quả này sát ngưỡng.

### 3.3 Chi phí khi MySQL khoẻ

Kaggle `db_timeouts`, lượt [`20261222T155016Z`](../performance/results/20261222T155016Z_db_timeouts_load/REPORT.md), commit `951a348`, đủ cả bốn
giới hạn, thứ tự trước → sau → sau → trước, 60 s mỗi pha:

| Tải | Đo | Trước | Sau | Ngưỡng |
|---|---|---:|---:|---|
| Hỗn hợp, 200 khách | p95 trung bình | 130 ms | 125 ms | tăng ≤ 10% |
| | Lỗi; lần chờ pool quá hạn | 0; 0 | 0; 0 | 0; 0 |
| | Chờ kết nối lâu nhất | 13 ms | 17 ms | |
| 100 khách, một SKU | Đơn/giây trung bình | 38,95 | 39,05 | giảm ≤ 10% |
| | Đơn bị từ chối | 0 | 3/4.443 (0,07%), đều là 503 | chỉ 503 |
| | Kho | khớp | khớp | khớp |

Chênh lệch −3,8% và +0,3% nhỏ hơn mức dao động giữa các lượt, nên kết luận là **không thấy chi phí**, không phải nhanh hơn.

Ngưỡng 10% của cả hai dòng đều được **nới từ 5%**: dòng đầu nới trước khi đo, vì Locust làm tròn p95 theo nấc 10 ms (một nấc ở 110 ms đã là
9%); dòng "đơn/giây" nới **sau khi thấy số đo** ở mục 3.2, vì hai cấu hình không từ chối đơn nào vẫn lệch nhau 8,6%. Kết quả cuối cũng đạt
ngưỡng 5% ban đầu.

### 3.4 Test tự động

`mvn -B verify`: 282 test unit + 2 test tích hợp xanh, gồm 4 luật ArchUnit và 5 test của `DatabaseTimeoutConfigTest`. Python: `scripts` 72 test,
`performance` 26 test.

### 3.5 Giám sát (OBS-01) chạy lại

Lượt [`20261222T161123Z_obs`](../performance/results/20261222T161123Z_obs/REPORT.md): 8/8 bước đạt. Báo lỗi sớm còn giúp **cảnh báo tỉ lệ
5xx bật sau 13,5 s khi MySQL chết, trước đây là 59,5 s**, vì lỗi xuất hiện ngay thay vì bị giữ 30 s (một lượt mỗi bên).

## 4. Đánh đổi

- **Đông khách tranh một SKU thì có 503 dù MySQL khoẻ.** Tỉ lệ phụ thuộc mạnh vào tốc độ máy: cùng 100 khách, lượt này 0,07%, lượt trước
  3,34%; ở 200 khách từng đo 53%. Thời gian chờ thường đã là 2,4–2,7 s, sát mốc 3 s. Khi cần thì tăng `DB_POOL_WAIT_MS` hoặc giảm tranh chấp.
- **Đơn chờ khoá quá 5 s bị từ chối**, trước đây là 10 s. Trong hai lượt sau ở mục 3.3, không đơn nào chạm hạn này.
- **Câu SQL nào chạy quá 10 s qua pool chính sẽ lỗi**, kể cả job dọn dữ liệu. Dữ liệu hiện nhỏ nên chưa gặp.
- **MySQL treo thì đơn đang ghi vẫn phải chờ khoảng 15 s**, vì hai giới hạn cộng dồn (mục 5).

## 5. Phát hiện thêm khi làm

- **Hai giới hạn cộng dồn khi MySQL treo.** Bộ số đầu tiên (chờ trả lời 15 s, ghi đơn 10 s) làm đơn chờ tới **25,3 s**, vượt 20 s. Hết hạn ghi
  đơn, driver mở một kết nối mới để gửi lệnh huỷ, và kết nối này lại chờ MySQL thêm một lần. Vì vậy hạ xuống 10 s và 5 s.
- **Script kiểm từng báo "Đạt" cho lỗi trên**, vì bước gửi lại đơn chỉ đếm đơn mà không xét thời gian. Đã thêm kiểm mức 20 s vào bước này.
- **Flash Sale có thể làm đơn của hai sản phẩm chờ nhau.** Khi hai sản phẩm cùng có sale, giữ khoá đơn sản phẩm A 5 s thì đơn sản phẩm B chờ
  3,15 s; không có sale thì 0,05 s. Nhiều khả năng do câu đọc giá sale có `FOR UPDATE` khoá cả dòng kế bên. Mới thử một lần, chưa đo dưới tải.

## 6. Chưa làm, việc tiếp theo

- Đo tải khi nhiều sản phẩm cùng Flash Sale, rồi quyết định có cần đổi cách khoá.
- Đo trên Kaggle mới dùng 1 BE. Với 2 BE, tổng số kết nối gấp đôi nên tỉ lệ 503 có thể khác.
- Chưa kiểm trường hợp mất mạng im lặng tới MySQL ở pool riêng của kiểm tra sẵn sàng (OBS-01).

## 7. Cách dùng và quay lui

- Kiểm lại: `python3 scripts/verify_db_timeouts.py --all` (stack tạm riêng, tự dọn); Kaggle: `SCENARIO = 'db_timeouts'`.
- Quay lui không cần build: `DB_POOL_WAIT_MS=30000`, `DB_CONNECT_TIMEOUT_MS=0`, `DB_SOCKET_TIMEOUT_MS=0`, `ORDER_PLACEMENT_TIMEOUT=10s`.
- Cấu hình: `application-mysql.yml`, `application.yml`, `compose.yaml`; bảng biến môi trường ở `README.md`.
