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

### 3.2. Các phần chưa chạy trong phiên này (Cần chạy bổ sung khi có môi trường)
- **MySQL 8.4 `EXPLAIN`:** Docker Desktop cục bộ chưa bật trong phiên này.
- **Đo tải Kaggle (`p95` trước/sau cho `GET /api/orders/me`):** 4 bộ token Kaggle CLI tại `GRACE-summary/Runs-management` đều trả về `401 Unauthorized` nên chưa kích hoạt được kernel đo trên Kaggle. Commit `36acd39` đã sẵn sàng để chạy lại khi có `kaggle.json` mới.
