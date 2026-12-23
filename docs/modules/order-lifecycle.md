# Vòng đời đơn

*Đối chiếu: `main` tại `20b19d7`, 23/12/2026. Thuộc tính: đúng dữ liệu, hiệu năng, dễ sửa. Yêu cầu: NFR-03, 12, 18.*

## 1. Kiến trúc

```mermaid
stateDiagram-v2
    [*] --> PENDING: khách đặt
    PENDING --> CONFIRMED: admin
    CONFIRMED --> SHIPPING: admin
    SHIPPING --> COMPLETED: admin
    PENDING --> CANCELLED: khách, admin, hoặc quá 30 phút
    CONFIRMED --> CANCELLED: admin
    COMPLETED --> [*]
    CANCELLED --> [*]
```

| Service | Việc |
|---|---|
| `OrderService` | Đặt đơn, xem [order-placement.md](order-placement.md) |
| `OrderStatusService` | Hủy, đổi trạng thái, tự hủy đơn quá hạn, lịch sử |
| `OrderQueryService` | Xem và tìm đơn, chỉ đọc |

- Mỗi lần đổi trạng thái là một transaction: khóa đơn, kiểm luật, hoàn kho nếu hủy, lưu đơn, ghi lịch sử.
- Luật chuyển trạng thái nằm ở `OrderStatus.canTransitionTo` trong `domain`.
- Job tự hủy chạy trên cả hai backend. Mỗi đơn một transaction, đơn đang bị khóa thì bỏ qua (`SKIP LOCKED`).

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-05: hủy hai lần cùng lúc thì hoàn kho hai lần | Khóa dòng đơn ngay trong câu đọc | Pessimistic lock |
| VĐ-13: khách bấm hủy lại thì nhận 409, tưởng hủy thất bại | Đơn đã hủy thì trả 200, không hoàn kho thêm | Thao tác idempotent |
| VĐ-13: hai admin ghi đè quyết định của nhau | Gửi `expectedStatus`, lệch thì 409 `ORDER_STATE_CHANGED` | Optimistic concurrency |
| VĐ-13: đơn chờ giữ hàng mãi | Job tự hủy sau 30 phút | Scheduler, Competing Consumers |
| VĐ-13: không biết ai đổi trạng thái | Bảng `order_status_history` và API xem lịch sử | Audit log |
| VĐ-08: một trang 20 đơn tốn 22 câu SQL | Tải đơn và món trong một câu, thêm 4 index | Giảm số lần gọi database |
| VĐ-26: `OrderService` làm cả bốn việc | Tách thành ba service | Tăng tính gắn kết |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| Thêm cột `version` cho đơn | Trạng thái chỉ đi một chiều nên so trạng thái là đủ, không phải sửa bảng |
| Hủy nhiều đơn trong một transaction | Giữ khóa nhiều sản phẩm chéo nhau, dễ deadlock với luồng đặt hàng |
| Lấy và khóa đơn quá hạn cũ nhất trong một câu | Khóa cả các dòng quét qua; một đơn lỗi chặn mọi đơn sau |

## 3. Trade-off

| Được | Mất |
|---|---|
| Hủy lại không báo lỗi oan | Đổi hợp đồng API: lần hủy thứ hai trả 200 thay vì 409 |
| Hàng tự về kho khi khách bỏ đơn | Bật lần đầu thì mọi đơn chờ cũ hơn 30 phút bị hủy |
| Trả lời được "ai hủy đơn của tôi" | Thêm một INSERT mỗi lần đổi |
| Tải trang đơn nhanh | Thêm 4 index phải cập nhật khi ghi đơn |

## 4. Kết quả trước và sau

**p95 `GET /api/orders/me`.** Kaggle, 16/11 (`60864d7`), 26/11 (`88c1262`, chưa sửa N+1) và
[10/12](../../performance/results/20261210T032612Z/REPORT.md) (`68f47bc`, đã sửa). Ngưỡng 100 ms ở 300 user:

| Số user | 16/11 | 26/11 | 10/12 | Trạng thái |
|---:|---:|---:|---:|---|
| 300 (tải chuẩn) | 78 ms | 27 ms | 15 ms | Đạt |
| 400 | 180 ms | 42 ms | 24 ms | Đạt |
| 500 | 710 ms | 64 ms | 34 ms | Đạt |

**Bản cuối, đo 23/12** (so với baseline đo lại cùng ngày): 93 → 33 ms ở 300 user, 250 → 69 ms ở 400 user, 790 → 60 ms ở 500 user.
Chi tiết: [results.md, mục 2.1](../results.md#21-bản-cuối-2312).

Số câu SQL cho một trang 20 đơn: 22 → tối đa 3, có test canh (`OrderSearchQueryCountTest`).

**Tính đúng khi tranh chấp**

| Bài kiểm | Trước | Sau | Môi trường |
|---|---|---|---|
| 4 request hủy cùng lúc một đơn | Có thể hoàn kho hai lần | Đều 200, hoàn kho 1 lần | 2 backend, H2 |
| Admin xác nhận cùng lúc khách hủy | – | Một bên thắng, kho khớp | 2 backend, H2 |
| 300 đơn quá hạn, cùng lúc có 2.428 đơn mới | Không có tự hủy | 300/300 được hủy, 0 deadlock, 0 lỗi 5xx | Docker, MySQL 8.4, 2 backend |

## 5. Hạn chế

- `expectedStatus` là tùy chọn. Client không gửi thì vẫn có thể ghi đè quyết định của admin khác.
- Tìm theo một phần mã đơn vẫn dùng `LIKE '%...%'` nên không dùng được index.
- Chạy file jar trực tiếp thì tự hủy đơn tắt mặc định; chỉ Compose bật sẵn (`ORDER_EXPIRY_ENABLED`).
- Chưa đo tải riêng cho việc hủy và đổi trạng thái.

**Nguồn:** [ADR L6](../../worklogs/2026-12-11_sonha_db_adr-order-status.md),
[tối ưu tìm đơn (L7)](../../worklogs/2026-12-10_hieunh_perf_l7-order-search-optimization.md),
[tách service](../../worklogs/2026-12-23_hieunh_infra_single-port-cloudflare.md).
