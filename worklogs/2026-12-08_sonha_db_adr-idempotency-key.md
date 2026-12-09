---
worklog_id: "WL-20261208-SONHA-001"
title: "ADR CONC-03: Idempotency-Key cho đặt hàng, timeout transaction đặt hàng"
date: "2026-12-08"
author:
  name: "Hà Xuân Sơn"
  username: "Sonha"
  student_id: "Chưa ghi nhận"
  role: "Developer"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "db"
status: "in-progress"
task_ref:
  issue: "L5 Đặt hàng / CONC-03 / Q4 (sheet tiến độ nhóm 14)"
  branch: "feat/l5-idempotency"
  commits:
    - "xem PR của nhánh feat/l5-idempotency"
tags:
  - "adr"
  - "idempotency"
  - "concurrency"
  - "availability"
  - "timeout"
---

# ADR CONC-03: Đặt hàng idempotent bằng `Idempotency-Key`, giới hạn thời gian transaction đặt hàng

**Trạng thái quyết định:** Chấp nhận. Đã kiểm trên H2 (test tự động) và MySQL 8.4 (chạy tay, mục 5).
**Còn thiếu:** số đo Kaggle `hotspot` và `stress` (mục 6.2). Kịch bản `retry` đã đo: 2,014 → 1,007 đơn/key (mục 6.1).

## 1. Tóm tắt nhanh

- **Vấn đề:**
  - `POST /api/orders` và `POST /api/cart/checkout` không nhận ra request gửi lại.
  - Client timeout sau khi server đã commit, gửi lại → **đơn thứ 2, kho bị trừ 2 lần**.
  - CONC-01 chỉ chống bán quá tồn, không chống đơn trùng.
- **Quyết định:**
  - Thêm header tuỳ chọn `Idempotency-Key`.
  - Server lưu `(user_id, key) → order_id` trong bảng `idempotency_keys`, **ghi chung transaction với đơn**.
  - Gửi lại cùng key thì trả đơn cũ (200 + `Idempotent-Replayed: true`).
  - Transaction đặt hàng có timeout 10 s; quá hạn thì rollback và trả 503 + `Retry-After`.
- **Thuộc tính chất lượng:**
  - Tính đúng dữ liệu: không có đơn trùng.
  - Availability: client và sau này Nginx với 2 BE gửi lại an toàn.
  - Performance: không treo tới 50 s vì khoá.

## 2. Bối cảnh

- Q1 (Nginx + 2 BE) cố ý **không** retry POST: khi một BE timeout, Nginx không biết BE đó đã trừ kho chưa.
  Vì vậy chỉ client mới gửi lại được, và server phải nhận ra request trùng.
- Code trước L5 không có timeout cho transaction đặt hàng. Một đơn xếp hàng sau SKU nóng có thể chờ
  khoá tới `innodb_lock_wait_timeout` = 50 s, trong khi client (Locust) bỏ cuộc sau 30 s mà server vẫn
  tạo đơn. Đây đúng là tình huống sinh ra đơn trùng khi client gửi lại.

## 3. Thiết kế

### 3.1 Luồng

```
Client (Idempotency-Key tuỳ chọn) → Controller: key sai định dạng → 400
└─ 1 transaction, timeout 10 s (lỗi gì cũng rollback cả key)
   1. Lấy khách đang hoạt động
   2. INSERT IGNORE idempotency_keys(user_id, idem_key, request_hash)
      └─ 0 dòng (key đã có) → ném DuplicateRequestException → rollback
           → NGOÀI transaction: đọc key
                ├─ hash khác → 422 IDEMPOTENCY_KEY_REUSED
                ├─ chưa thấy / chưa có order_id → 409 REQUEST_IN_PROGRESS + Retry-After
                └─ giống → đọc đơn → 200 + Idempotent-Replayed: true
   3. (chỉ checkout) khoá giỏ FOR UPDATE
   4. Trừ kho nguyên tử theo id tăng dần (CONC-01, giữ nguyên)
   5. Lưu đơn PENDING + order_items + lịch sử kho SALE
   6. UPDATE idempotency_keys SET order_id
→ commit → 201
Quá 10 s / không lấy được kết nối DB → rollback → 503 SERVICE_BUSY + Retry-After: 1
```

### 3.2 Pattern / tactic

| Tình huống | Pattern / tactic | Áp dụng |
|---|---|---|
| Timeout rồi gửi lại | Idempotency Key (Idempotent Receiver) | Key đã có → trả đơn cũ, không trừ kho |
| Bấm đúp, 2 request vào 2 BE | Ràng buộc unique trong DB làm khoá dùng chung | `PRIMARY KEY(user_id, idem_key)`; `INSERT IGNORE` của request sau **chờ** request trước commit |
| BE chết giữa transaction | Unit of Work (`TransactionRunner`) | Key ghi chung transaction → rollback cùng đơn, không kẹt |
| Lần đầu 409 hết hàng, gửi lại | Chỉ ghi nhớ kết quả thành công | Lỗi → dòng key bị rollback → gửi lại xử lý như mới |
| Cùng key, body khác | Request fingerprint | SHA-256 của body chuẩn hoá; khác → 422 |
| Chờ khoá quá lâu | Timeout (fail fast) + Retry phía client | Transaction 10 s → 503 + `Retry-After` |

### 3.3 Chi tiết đáng chú ý

1. **`INSERT IGNORE` thay cho bắt lỗi duplicate key.** Exception duplicate làm transaction thành
   rollback-only. Với InnoDB, khi key trùng một dòng **chưa commit**, `INSERT IGNORE` chờ khoá:
   - transaction kia commit → câu INSERT trả 0;
   - transaction kia rollback → câu INSERT của mình thành công.
2. **Trả đơn cũ phải đọc NGOÀI transaction.** MySQL mặc định REPEATABLE READ. Lần đọc đầu
   (`activeUser`) đã chốt snapshot từ trước khi request kia commit, nên đọc thường bên trong
   transaction sẽ không thấy đơn vừa tạo. Không dùng `SELECT … FOR UPDATE` để né việc này: nhiều request
   cùng giữ khoá S (do `INSERT IGNORE` trùng) rồi cùng xin nâng lên khoá X sẽ deadlock lẫn nhau.
3. **Checkout claim key TRƯỚC khi khoá giỏ.** Nếu khoá giỏ trước, request trùng chờ ở khoá giỏ; đến lượt
   thì giỏ đã bị xoá, và nó trả 409 "Giỏ hàng trống" thay vì đơn cũ.
4. **Key theo từng khách, phân biệt hoa thường.** Khoá chính là `(user_id, idem_key)`. Cột là `ascii_bin`
   vì collation mặc định `*_ci` coi "Ab" = "ab".
5. **Fingerprint** = `ORDER|tên|sđt|địa chỉ|dòng hàng sort theo productId`. Checkout là
   `CHECKOUT|tên|sđt|địa chỉ`. Key đã dùng cho checkout thì không dùng lại cho mua ngay được (422).
6. **Timeout:** `TransactionRunner.execute(Duration, …)`. Spring đổi hạn chót thành query timeout cho mọi
   câu SQL (JDBC và Hibernate). Hết hạn hoặc không lấy được kết nối thì ném `ServiceBusyException` → 503,
   dùng lại handler sẵn có của bulkhead (PR #7). Cấu hình `app.order.placement-timeout` (mặc định 10s).
7. **Dọn key:** `IdempotencyKeyCleanupJob` xoá key cũ hơn `app.idempotency.retention` (24h), chạy mỗi giờ.
   Mốc thời gian tính trong DB để cùng đồng hồ với `created_at`. Nhiều BE cùng chạy job này cũng vô hại.

### 3.4 Quy ước cho client

- Mỗi **lần đặt hàng** sinh 1 key (UUID), không phải mỗi lần bấm.
- Gặp lỗi mạng, timeout, `503`, `409 CONCURRENT_CHANGE` hoặc `409 REQUEST_IN_PROGRESS` thì gửi lại
  **cùng key**: tối đa 3 lần, chờ 0,5 s → 1 s → 2 s, cộng jitter.
- Gặp `400`, `404`, `409 BUSINESS_CONFLICT` (hết hàng, giỏ trống) hoặc `422` thì **không** gửi lại.
  Muốn đặt lại thì dùng key mới.
- Không gửi header thì hành vi giống hệt trước L5 (hợp đồng API không đổi).

## 4. Đánh đổi

- Mỗi đơn có key tốn thêm 1 `INSERT` + 1 `UPDATE`, và thêm một bảng phải dọn. Chênh lệch hiệu năng đo ở mục 6.
- Key chỉ được nhớ 24h. Gửi lại sau đó sẽ thành đơn mới.
- Request trùng phải **chờ** request đầu xong, nên khi SKU nóng thì cũng chờ theo. Thời gian chờ bị chặn
  bởi timeout 10 s.
- Nút thắt ~48 đơn/s trên một SKU nóng **không** thay đổi (CONC-01); hướng xử lý vẫn là chia tồn kho
  thành nhiều dòng (Sharding), chưa làm ở Phase 2.
- Tầng ứng dụng vẫn nhận các exception hạ tầng (timeout), nhưng chúng được dịch sang `ServiceBusyException`
  ở adapter `SpringTransactionRunner`, nên ArchUnit vẫn xanh.

## 5. Kiểm chứng

### 5.1 Test tự động (H2, `mvn verify`: 167 test xanh)

**`OrderIdempotencyApiTest`** (9 ca, MockMvc):
- Không có header thì hành vi như cũ.
- Gửi lại cùng key → 200, cùng `id`, kho trừ 1 lần, 1 dòng SALE.
- Cùng key khác body → 422.
- Lần đầu 409 hết hàng → nhập thêm hàng → gửi lại cùng key → 201.
- 2 khách khác nhau dùng cùng giá trị key → 2 đơn.
- Key phân biệt hoa thường.
- Key sai định dạng → 400.
- Checkout gửi lại → đơn cũ chứ không báo "giỏ trống".
- Key đã dùng cho checkout → 422 khi dùng cho mua ngay.

**`OrderIdempotencyConcurrencyTest`** (9 lần chạy):
- 20 luồng cùng key → đúng 1 đơn; 19 luồng còn lại nhận lại đơn đó (lặp 3 lần).
- 5 checkout cùng key → 1 đơn, giỏ trống (lặp 3 lần).
- Các key khác nhau → các đơn độc lập.
- Khoá dòng sản phẩm lâu hơn timeout 1 s → `ServiceBusyException`, không đơn, kho không đổi, không còn
  key; nhả khoá rồi gửi lại → tạo đơn.
- Job dọn chỉ xoá key quá hạn.

H2 không huỷ được lúc đang chờ khoá dòng, nên trong test lỗi 503 chỉ xuất hiện sau khi khoá được nhả
(~2,5 s). MySQL thì huỷ đúng hạn (mục 5.2).

### 5.2 MySQL 8.4 chạy tay (container tạm, JAR thật, `ORDER_PLACEMENT_TIMEOUT=2s`)

| Kiểm tra | Kết quả |
|---|---|
| Flyway V1→V3 | Thành công |
| Gửi lại tuần tự cùng key | 201 rồi 200, `Idempotent-Replayed: true`, cùng id, kho −1 |
| Cùng key, body khác | 422 `IDEMPOTENCY_KEY_REUSED` |
| `Key-A` và `key-a` | 2 đơn (`ascii_bin` đúng) |
| 30 request cùng key bắn cùng lúc | 1 × 201 + 29 × 200, 1 đơn, kho −1 |
| Giữ `FOR UPDATE` dòng sản phẩm 6 s | 503 `SERVICE_BUSY`, `Retry-After: 1` sau **2,1 s**; không còn key, kho không đổi. Gửi lại sau khi nhả khoá → 201 |
| 5 checkout cùng key | 1 × 201 + 4 × 200, 1 đơn, giỏ trống |
| `lock_deadlocks`, `lock_timeouts` của InnoDB | 0, 0 |
| SQL dọn key (`TIMESTAMPADD`) | Xoá đúng 1 dòng quá hạn |

## 6. Đo trên Kaggle

- Kịch bản mới `LOAD_SCENARIO=retry` (`performance/locustfile_retry.py`): mỗi đơn gửi xong lại gửi lần 2
  với cùng key, mọi user mua chung 1 SKU, think time 0,5–1,5 s.
  - Pha `retry_nokey_50` không gửi header, tức hành vi của `main`.
  - Pha `retry_key_50` gửi header.
- `hotspot` và `stress` nay gửi key cho mọi đơn. So với lần đo gần nhất của `main` để xem tốn thêm bao
  nhiêu.

### 6.1 retry — commit `9285df2`, [20261208T122041Z](../performance/results/20261208T122041Z/REPORT.md)

Kaggle CPU 4 luồng, MySQL 8.0.46, 50 user, mỗi pha 90 s, một lượt đo.

| Chỉ số | `retry_nokey_50` (như `main`) | `retry_key_50` (L5) |
|---|---:|---:|
| Lần gửi đầu thành công (= số key) | 1.918 | 3.507 |
| Đơn trong DB | 3.862 | 3.532 |
| **Đơn/key** | **2,014** | **1,007** |
| Lần gửi lại tạo đơn thứ 2 (`duplicate_order`) | 1.903 / 1.903 (100%) | **0 / 3.505** |
| p50 / p95 lần gửi đầu | 610 / 810 ms | 170 / 320 ms |
| p50 / p95 lần gửi lại | 620 / 810 ms | 9 / 160 ms (trả lại đơn cũ) |
| Toàn vẹn tồn kho (tồn đầu − đã bán = tồn cuối = tổng movements) | OK | OK |
| Deadlock / lock timeout InnoDB | 0 / 0 | 0 / 0 |
| 503 `SERVICE_BUSY` | 0 | 0 |

- **Không có key, mỗi lần gửi lại đều thành đơn thứ hai, có trừ kho thật** (2,014 đơn/key). Đây là lỗi
  mà L5 nhắm tới, nay đã đo được trên MySQL thật.
- **Có key, không lần gửi lại nào tạo đơn mới.** 25 đơn dư so với số key là request lần đầu còn đang
  chạy khi Locust dừng (≤ 50 user), không phải đơn trùng: mọi lần gửi lại đều nhận 200
  `Idempotent-Replayed`.
- **Lợi ích phụ:** lần gửi lại chỉ đọc bảng key, không xếp hàng vào khoá dòng SKU nóng. Trong cùng 90 s,
  số đơn thật phục vụ được tăng từ 1.918 lên 3.507, và p95 lần gửi đầu giảm từ 810 ms xuống 320 ms.
  Khi không có key, một nửa sức chứa của dòng nóng bị phí vào đơn trùng.
- **Giới hạn:** chỉ một lượt đo. Hai pha chạy nối tiếp trên cùng DB, pha sau có nhiều dữ liệu hơn.
  Tổng số đơn/s trên dòng nóng ở hai pha gần nhau (42,9 và 39,2), khớp với trần ~40–48 đơn/s đã ghi ở
  ADR CONC-01. Không suy ra rằng idempotency làm hệ thống nhanh hơn nói chung.

### 6.2 hotspot, stress (chưa chạy)

| Kịch bản | `main` | `feat/l5-idempotency` |
|---|---|---|
| hotspot: đơn/s, p95 | | |
| stress: p95 `POST /api/orders` | | |
