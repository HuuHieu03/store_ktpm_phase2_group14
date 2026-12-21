---
worklog_id: "WL-20261210-HIEUNH-001"
title: "L7: Xử lý N+1 query và bổ sung index tìm kiếm đơn hàng"
date: "2026-12-10"
author:
  name: "Nguyễn Hữu Hiệu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "2.0h"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "perf"
status: "completed"
task_ref:
  issue: "L7"
  branch: "feat/l7-order-search-optimization"
  commits:
    - "36acd39"
tags:
  - "l7"
  - "n-plus-one"
  - "indexing"
  - "order-search"
  - "flyway"
---

# L7: Xử lý N+1 query và bổ sung index tìm kiếm đơn hàng

## 1. Tóm tắt

- **Vấn đề:** `OrderService.search(...)` trước đây gọi `OrderSearchStore.search(...)` (2 SQL queries: `COUNT` + `SELECT id`), sau đó lặp gọi `orderRepository.findById(id)` cho từng đơn hàng (`2 + N` queries, với `size=20` phát sinh tới 22 queries/request). Đồng thời `JdbcOrderSearchStore` dùng điều kiện `(? IS NULL OR ...)` khiến MySQL optimizer khó tận dụng composite index theo `ORDER BY created_at DESC, id DESC`.
- **Thay đổi:**
  - Bổ sung `OrderRepository.findAllByIds(List<Long> ids)` và `SpringDataOrderRepository.findAllWithItemsByIdIn(Collection<Long> ids)` dùng `@EntityGraph(attributePaths = "items")`, nạp toàn bộ trang đơn hàng + chi tiết `items` trong **1 query duy nhất** và giữ nguyên thứ tự ID trả về từ `OrderSearchStore`.
  - Tái cấu trúc `JdbcOrderSearchStore` sang xây dựng mệnh đề `WHERE` động chỉ gắn các bộ lọc thực sự được truyền vào.
  - Thêm Flyway migration `V4__orders_search_indexes.sql` tạo 4 composite index khớp với các tổ hợp lọc và `ORDER BY created_at DESC, id DESC`.
- **Kiểm chứng:** `./mvnw clean verify` chạy thành công toàn bộ 180 test (178 Surefire + 2 Failsafe), trong đó `OrderSearchQueryCountTest` xác nhận tối đa 3 SQL queries cho 1 trang 20 đơn hàng đầy đủ `items`.

---

## 2. Chi tiết thay đổi

| Thành phần | Thay đổi |
| :--- | :--- |
| `src/main/java/vn/edu/sales/application/port/out/OrderRepository.java` | Thêm `List<Order> findAllByIds(List<Long> ids)` |
| `src/main/java/vn/edu/sales/infrastructure/persistence/order/SpringDataOrderRepository.java` | Thêm `@EntityGraph(attributePaths = "items") List<OrderJpaEntity> findAllWithItemsByIdIn(Collection<Long> ids)` |
| `src/main/java/vn/edu/sales/infrastructure/persistence/order/OrderRepositoryAdapter.java` | Triển khai `findAllByIds` (trả về rỗng ngay nếu danh sách ID rỗng, bảo toàn thứ tự ID) |
| `src/main/java/vn/edu/sales/application/services/OrderService.java` | Thay vòng lặp `findById` trong `search(...)` bằng `orderRepository.findAllByIds(result.orderIds())` |
| `src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderSearchStore.java` | Tạo `WHERE` động theo `customerUserId`, `status`, `code` |
| `src/main/resources/db/migration/V4__orders_search_indexes.sql` | Thêm `idx_orders_user_status_created_id`, `idx_orders_user_created_id`, `idx_orders_status_created_id`, `idx_orders_created_id` |
| `src/test/java/vn/edu/sales/infrastructure/persistence/OrderSearchQueryCountTest.java` | Test đếm số câu JDBC statement thực thi tại tầng `DataSource` |

---

## 3. Kết quả kiểm chứng

### 3.1. Số lượng SQL Query & Tính đúng đắn (H2 `MODE=MySQL`)
```text
./mvnw clean verify
- Surefire: Tests run: 178, Failures: 0, Errors: 0, Skipped: 0
  - OrderSearchQueryCountTest:
    * searchAll(page=0, size=20, 2 items/order): <= 3 SQL queries (pass)
    * searchMine(page=0, size=20, 2 items/order): <= 4 SQL queries (1 user lookup + <= 3 search, pass)
    * searchAll empty page: <= 2 SQL queries (không bắn query batch fetch, pass)
  - ArchitectureTest: 4/4 pass
- Failsafe: Tests run: 2, Failures: 0, Errors: 0, Skipped: 0
- BUILD SUCCESS
```

### 3.2. Kết quả chạy thực tế trên Kaggle CPU + MySQL 8.0.46 (`20261210T032612Z`, commit `68f47bc`)

#### Đối chiếu độ trễ `GET /api/orders/me` (Apples-to-Apples trên Kaggle 4 vCPU, MySQL 8.0):

| Mốc tải | Baseline ban đầu (`16/11`, `60864d7`) | Trước L7 - đã có Caffeine+Bulkhead (`26/11`, `0ee48ea`) | **Sau L7 (`10/12`, `68f47bc`)** | Chênh lệch so với Trước L7 (`26/11`) |
| :--- | ---: | ---: | ---: | ---: |
| **300 users (`stress_300`)** | `p50=17ms` · `p95=78ms` · `p99=130ms` | `p50=12ms` · `p95=27ms` · `p99=51ms` | **`p50=7ms` · `p95=15ms` · `p99=43ms`** | **`p50 -41.7%` · `p95 -44.4%`** |
| **500 users (`stress_500`)** | `p50=210ms` · `p95=710ms` · `p99=900ms` | `p50=21ms` · `p95=64ms` · `p99=99ms` | **`p50=10ms` · `p95=34ms` · `p99=86ms`** | **`p50 -52.4%` · `p95 -46.9%`** |

- Đạt chuẩn **SLO S2 (`GET /api/orders/me p95 <= 100 ms` ở 300 user)** với `p95 = 15 ms` (0 lỗi trên 1.325 requests ở 300u và 0 lỗi trên 2.007 requests ở 500u).
- Chi phí ghi đơn (`POST /api/orders`) ở 500u giữ ổn định: `p50 = 38 ms`, `p95 = 78 ms` (so với `34 ms` / `77 ms` trước đó), chứng tỏ index mới không làm chậm luồng tạo đơn.
- *(Ghi chú: Ở pha `stress_500`, `POST /api/auth/login` có 11/2.012 lỗi 503 từ Bulkhead BCrypt; toàn bộ 2.007 request `GET /api/orders/me` thành công 100%).*

#### Kết quả `EXPLAIN` trên MySQL 8.0.46 (`single_store_team.orders`, 4.312 dòng):
- `WHERE user_id = 1 AND status = 'PENDING' ORDER BY created_at DESC, id DESC LIMIT 20`: `type=ref`, `key=idx_orders_user_created_at`, `Extra=Using where; Backward index scan` (không `filesort`, không full scan).
- `WHERE user_id = 1 ORDER BY created_at DESC, id DESC LIMIT 20`: `type=ref`, `key=idx_orders_user_created_at`, `Extra=Backward index scan; Using index`.
- `WHERE status = 'PENDING' ORDER BY created_at DESC, id DESC LIMIT 20`: `type=ref`, `key=idx_orders_status_created_at`, `Extra=Using where; Backward index scan; Using index`.
- `ORDER BY created_at DESC, id DESC LIMIT 20` (không lọc): `type=index`, `key=idx_orders_created_id`, `rows=20`, `Extra=Using index`.

Minh chứng lưu tại `performance/results/20261210T032612Z/` (gồm `REPORT.md`, `summary.csv`, `*_stats.csv`, `explain_orders.txt`).
