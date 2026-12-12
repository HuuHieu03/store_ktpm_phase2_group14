---
worklog_id: "WL-20261211-SONHA-001"
title: "ADR L6: Huỷ đơn idempotent, chống ghi đè quyết định, lịch sử trạng thái, tự huỷ đơn quá hạn"
date: "2026-12-11"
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
  issue: "L6 Huỷ đơn / đổi trạng thái (sheet tiến độ nhóm 14)"
  branch: "feat/l6-order-status"
  commits:
    - "xem PR của nhánh feat/l6-order-status"
tags:
  - "adr"
  - "idempotency"
  - "concurrency"
  - "audit"
  - "competing-consumers"
---

# ADR L6: Luồng huỷ đơn và đổi trạng thái

**Trạng thái quyết định:** Chấp nhận. Đã kiểm trên H2 (test tự động) và MySQL 8.4 với 2 backend (mục 5).

## 1. Vấn đề và quyết định

| # | Tình huống | Trước L6 | Pattern / tactic | Sau L6 |
|---|---|---|---|---|
| 1 | Khách huỷ, mất phản hồi, bấm huỷ lại | 409, khách tưởng huỷ thất bại | Thao tác idempotent tự nhiên | 200 kèm đơn CANCELLED, kho hoàn 1 lần |
| 2 | Admin huỷ dựa trên trang cũ, đơn đã được admin khác xác nhận | Ghi đè quyết định của nhau | Optimistic concurrency | Gửi `expectedStatus`; lệch → 409 `ORDER_STATE_CHANGED` |
| 3 | Đơn PENDING giữ hàng mãi | Không ai thả | Scheduler + Competing Consumers | Job tự huỷ (mặc định **tắt**) |
| 4 | Huỷ lúc SKU đang bị tranh khoá | Chờ tới 50 s | Timeout (fail fast) | Quá 10 s → rollback, 503 + `Retry-After` |
| 5 | "Ai huỷ đơn của tôi?" | Chỉ biết người huỷ, qua lịch sử kho | Audit log | Bảng `order_status_history` + API cho admin |

## 2. Thiết kế

- **`OrderStatusService`** tách khỏi `OrderService`: gom toàn bộ việc đổi trạng thái vào một chỗ. Luồng đặt
  hàng (L5) không đổi. Luật chuyển trạng thái nằm ở domain, `OrderStatus.canTransitionTo`.
- **Mọi lần đổi trạng thái** chạy trong 1 transaction có timeout: khoá dòng đơn → kiểm luật → hoàn kho (nếu
  huỷ) → lưu đơn → ghi lịch sử. Rollback thì lịch sử cũng mất theo.
- **Job tự huỷ** đọc danh sách id quá hạn (không khoá), rồi với từng id mở 1 transaction riêng và
  `SELECT … WHERE id = ? FOR UPDATE SKIP LOCKED`.

### Chi tiết đáng chú ý

1. **`expectedStatus` thay cho cột `version`.** Không phải sửa bảng `orders`. State machine chỉ đi một chiều
   nên không có trường hợp A→B→A mà so trạng thái bỏ sót. Admin bấm trùng quyết định (cùng huỷ) vẫn nhận 200.
2. **1 đơn / 1 transaction.** Gom nhiều đơn sẽ giữ khoá sản phẩm chéo giữa các đơn, phá thứ tự khoá tăng
   dần theo id của luồng đặt hàng (CONC-01), dễ deadlock. Đơn lỗi cũng không kéo đơn khác rollback theo.
3. **Khoá theo khoá chính.** Không dùng một câu `… ORDER BY created_at LIMIT 1 FOR UPDATE`: nó khoá cả các
   dòng quét qua, và đơn hoàn kho lỗi sẽ chặn mọi đơn phía sau.
4. **Mốc quá hạn dùng giờ ứng dụng.** `orders.created_at` do ứng dụng ghi; `compose.yaml` để JDBC ở
   Asia/Bangkok còn MySQL ở UTC, nên so với giờ DB lệch 7 giờ (đã thấy thật khi chạy thử).
5. **SQL thuần cho `SKIP LOCKED`.** Hibernate 6.6 bỏ qua gợi ý này trên H2 mà không báo lỗi.
6. **Không ghi lịch sử lúc đặt hàng**, để `POST /api/orders` không thêm INSERT. Bước đầu trong API lịch sử lấy
   từ dòng `orders`.

## 3. Bật job tự huỷ

`ORDER_EXPIRY_ENABLED=true` (tuỳ chọn `ORDER_PENDING_TTL`, mặc định 30m). **Lưu ý:** bật lên là mọi đơn PENDING
cũ trong DB bị huỷ ở lượt chạy kế tiếp, kể cả đơn mẫu để demo.

## 4. Đánh đổi

- **Đổi hợp đồng API:** huỷ lần 2 từ 409 thành 200. Client nào dựa vào 409 để báo "đã huỷ rồi" phải sửa.
- `expectedStatus` là tuỳ chọn: client không gửi thì không được bảo vệ khỏi tình huống 2.
- Mỗi lần đổi trạng thái tốn thêm 1 INSERT.
- Các lần đổi trạng thái trước V4 không có trong lịch sử.
- Chưa giới hạn số đơn PENDING mỗi khách, nên vẫn giữ hàng ảo được trong tối đa 30 phút.

## 5. Kiểm chứng

- **`mvn verify`:** 203 test + 2 test tích hợp xanh, gồm ArchUnit. Test mới: `OrderStatusServiceTest`,
  `OrderStatusApiTest`, `OrderStatusConcurrencyTest`. Cố ý phá 6 hành vi chính thì test đều đỏ.
- **MySQL 8.4, 2 backend, bật job** (TTL 40 s, timeout 3 s):
  - Huỷ 2 lần qua 2 backend: 200, 200, kho hoàn 1 lần.
  - Giữ khoá dòng sản phẩm hoặc dòng đơn: lệnh huỷ nhận 503 sau 3,0 s; thả khoá rồi gửi lại thì 200.
  - Đơn đang bị khoá: job bỏ qua, huỷ đơn kế tiếp; lượt sau quay lại huỷ.
  - 300 đơn quá hạn, vừa có khách huỷ vừa có 2.428 đơn mua mới cùng lúc: 300/300 được huỷ (khách 177, job 123),
    0 deadlock, 0 lỗi 5xx, không đơn nào hoàn kho 2 lần, tồn kho khớp.
- **Chưa đo:** Kaggle cho L6.
