---
worklog_id: "WL-20261210-HIEUNH-002"
title: "L3: Optimistic Lock cho cập nhật sản phẩm, khóa ghi đè tồn kho và phân trang lịch sử kho"
date: "2026-12-10"
author:
  name: "Nguyễn Hữu Hiệu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "2.0h"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "arch"
status: "completed"
task_ref:
  issue: "L3"
  branch: "feat/l3-admin-product-inventory"
  commits: []
tags:
  - "l3"
  - "optimistic-locking"
  - "inventory"
  - "pagination"
  - "openapi"
---

# L3: Quản lý sản phẩm & tồn kho phía Admin (Optimistic Lock + Phân trang lịch sử kho)

## 1. Tóm tắt

- **Vấn đề:**
  1. `PUT /api/products/{id}` trước đây không kiểm tra `version` nên 2 admin sửa cùng lúc có thể ghi đè âm thầm (Lost Update).
  2. `PUT /api/products/{id}` và `PATCH /api/products/{id}/stock` cho phép ghi đè số tồn tuyệt đối thay vì đi qua luồng điều chỉnh kho tương đối (`adjustments`).
  3. `GET /api/admin/products/{productId}/inventory` trả toàn bộ lịch sử kho không phân trang, và `InventoryService.adjust(...)` tải toàn bộ lịch sử chỉ để tìm lại 1 bản ghi vừa ghi.
- **Thay đổi:**
  - Bắt buộc `version` trong `UpdateProductRequest` (`PUT /api/products/{id}`); khi `version` không khớp với bản ghi hiện tại thì ném `BusinessConflictException` (HTTP `409 Conflict`).
  - Loại bỏ `stockQuantity` khỏi `PUT /api/products/{id}` và gỡ bỏ endpoint `PATCH /api/products/{id}/stock`; mọi thay đổi tồn kho từ Admin phải đi qua `POST /api/admin/products/{productId}/inventory/adjustments`.
  - Bổ sung phân trang `page`/`size` (`MovementPage`) cho `GET /api/admin/products/{productId}/inventory` (sắp xếp `created_at DESC, id DESC`), và đổi `InventoryService.adjust(...)` sang tra cứu theo `reference_code` ($O(1)$).
  - Cập nhật `docs/openapi.json` và bổ sung test đồng thời (`AdminProductAndInventoryL3Test`).
- **Kiểm chứng:** `./mvnw clean verify` pass toàn bộ 180 test (178 Surefire + 2 Failsafe), `BUILD SUCCESS`.

---

## 2. Chi tiết thay đổi

| Thành phần | Thay đổi |
| :--- | :--- |
| `src/main/java/vn/edu/sales/api/system/product/ProductController.java` | Thêm `@NotNull Long version`, bỏ `stockQuantity` khỏi `UpdateProductRequest`; xóa `@PatchMapping("/{id}/stock")` |
| `src/main/java/vn/edu/sales/application/services/ProductService.java` | Kiểm tra `Objects.equals(existing.version(), expectedVersion)` (ném 409 khi lệch), giữ nguyên `stockQuantity`, xóa `updateStock` |
| `src/main/java/vn/edu/sales/application/port/out/InventoryStore.java` | Thêm `byProduct(Long, int, int)`, `findByReferenceCode(String)` và `record MovementPage` |
| `src/main/java/vn/edu/sales/infrastructure/persistence/product/JdbcInventoryStore.java` | Triển khai phân trang SQL (`COUNT(*)` + `LIMIT/OFFSET` theo `created_at DESC, id DESC`) và `findByReferenceCode` |
| `src/main/java/vn/edu/sales/application/services/InventoryService.java` | Thêm `byProduct(productId, page, size)` và tối ưu `adjust(...)` đọc theo `reference_code` |
| `src/main/java/vn/edu/sales/api/system/product/InventoryController.java` | Nhận `page` (mặc định `0`), `size` (mặc định `20`), trả `MovementPage` |
| `docs/openapi.json` | Gỡ `/api/products/{id}/stock`, cập nhật `UpdateProductRequest` và schema phân trang lịch sử kho |
| `src/test/java/vn/edu/sales/api/AdminProductAndInventoryL3Test.java` | Test 2 admin PUT đồng thời (`200` + `409`), khóa ghi đè tồn kho, và phân trang 45 bản ghi lịch sử kho |

---

## 3. Kết quả kiểm chứng

```text
./mvnw clean verify
- Surefire: Tests run: 178, Failures: 0, Errors: 0, Skipped: 0
  - AdminProductAndInventoryL3Test: 3/3 pass
    * concurrentAdminPutWithSameVersionAllowsOneSuccessAndRejectsSecondWith409 (200 & 409)
    * putRequiresVersionAndCannotOverwriteStockAndPatchStockIsRemoved
    * inventoryHistoryIsPaginatedAndRejectsInvalidPagination (45 records across 3 pages + 400 on invalid bounds)
  - ArchitectureTest: 4/4 pass
- Failsafe: Tests run: 2, Failures: 0, Errors: 0, Skipped: 0
- BUILD SUCCESS
```
