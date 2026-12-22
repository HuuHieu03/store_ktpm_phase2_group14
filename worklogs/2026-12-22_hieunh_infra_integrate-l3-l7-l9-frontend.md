---
worklog_id: "WL-20261222-HIEUNH-001"
title: "Tích hợp L3, L7, L9 và frontend vào main; lưu ý và tiến độ còn lại"
date: "2026-12-22"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "infra"
status: "completed"
task_ref:
  issue: "L3, L7, L9, frontend"
  branch: "feat/hieu-l7-l3-integrated, feat/l9-read-replica, fix/frontend-admin-l3-api"
  commits:
    - "d7a7aa3"
    - "0a1a668"
    - "f5aecbd"
    - "5a8e194"
    - "e477a5a"
tags:
  - "integration"
  - "ci"
  - "branch-protection"
  - "progress"
---

# Tích hợp L3, L7, L9 và frontend vào `main`

## 1. Tóm tắt

- **Vấn đề:** L3, L7, L9 và phần frontend còn lại nằm ở nhánh riêng; PR #13 bị conflict; CI của `main` đỏ từ PR #17.
- **Kết quả:** tất cả đã vào `main`, CI xanh cả job `test` và `mysql`.
- **Tác động:** API quản trị sản phẩm và kho đã đổi (mục 4). Từ nay `main` chỉ nhận PR có CI xanh.

## 2. Mục tiêu & phạm vi

- [x] Gỡ conflict, sửa CI, merge theo thứ tự L3+L7 → L9 → số liệu L9 → frontend.
- [x] Sửa mọi chỗ trong repo còn gọi API cũ.
- Ngoài phạm vi: đo lại hiệu năng, chạy lại failover L9.

## 3. Công việc đã làm

| PR | Nội dung | Người làm |
|---|---|---|
| #16 (21/12) | L4: hết lỗi 409 khi thêm giỏ hàng đồng thời; sửa CI | Sơn |
| #17 (21/12) | Circuit breaker cho Redis | dagoustic |
| #18 | L3 (khoá lạc quan, phân trang lịch sử kho) và L7 (tìm đơn hàng, migration V5); bổ sung OpenAPI còn thiếu của #17 | Hiếu |
| #13 | L9: MySQL replica, backup, failover, đọc danh mục từ replica | Sơn |
| #15 | Số liệu Kaggle của L9 | Sơn |
| #19 | Frontend: đơn hàng, thanh toán, quản trị; sửa `Admin.jsx` theo API L3 | ThanhDuy, Hiếu |

**Lỗi gặp khi tích hợp**
- **CI của `main` đỏ:** #17 thêm `GET /api/admin/metrics/redis-circuit-breaker` nhưng không ghi vào `docs/openapi.json`. Đã bổ sung.
- **Conflict L9 với #17:** cả hai cùng sửa `application.yml` và `RedisProductCache`. Đã giữ cả hai; cache danh mục của L9 cũng đi qua circuit breaker.
- **Trang quản trị không hợp API L3:** sửa sản phẩm sẽ lỗi 400, lịch sử kho luôn trống. Đã sửa. Form đọc lại sản phẩm khi mở, vì danh sách có thể là bản cache tới 10 giây và `version` trong đó đã cũ.

## 4. Lưu ý cho cả nhóm

**API quản trị đã đổi (L3)**

| API | Cách dùng mới |
|---|---|
| `PUT /api/products/{id}` | Bắt buộc gửi `version` vừa đọc; lệch thì 409. Không sửa tồn kho |
| `PATCH /api/products/{id}/stock` | Đã bỏ. Dùng `POST /api/admin/products/{productId}/inventory/adjustments` |
| `GET /api/admin/products/{productId}/inventory` | Có `page`/`size` (mặc định 20, tối đa 100), mới nhất trước, dữ liệu nằm trong `items` |

- `version` tăng cả khi tồn kho đổi (bán hàng, điều chỉnh kho). Admin mở form lâu có thể nhận 409: đóng, mở lại rồi lưu.

**Quy trình**
- `main` đã bật bảo vệ: PR phải xanh `test` và `mysql`, cấm force push và xoá nhánh. Tài khoản admin của repo vẫn bỏ qua được, chỉ nên dùng khi khẩn cấp.
- Thêm, đổi hoặc bỏ endpoint thì phải sửa `docs/openapi.json` và số lượng endpoint trong `scripts/test_openapi.py`, nếu không CI đỏ.
- Migration tiếp theo là **V6**. Không sửa file V1–V5 đã merge.
- Nhánh cũ nên gộp `main` trước khi làm tiếp. Nhánh tách trước #16 sẽ đỏ job `mysql`.

**Cấu hình**
- Replica (L9) mặc định tắt, danh mục đọc DB chính. Muốn bật thì chạy theo hướng dẫn `compose.replication.yaml` trong README.
- Chạy frontend: `cd frontend`, `npm ci`, `npm run dev`; mặc định gọi backend ở cổng 18080, đổi bằng biến `API_TARGET`.

## 5. Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| CI `test` + `mysql` (MySQL thật, 2 backend, Nginx) cho #18, #13, #19 và `main` sau #15 | Xanh |
| `mvnw verify` ở máy, bản gộp L3+L7+L9 | 247 test qua (245 + 2 IT) |
| Test script Python / frontend | 32 qua / 13 qua, `npm run build` thành công |
| Chạy thử 16 bước qua API (H2): đăng ký, giỏ đồng thời, checkout, đặt trùng khoá, huỷ 2 lần, hoàn kho, hai admin cùng sửa, phân quyền, đăng xuất | 16/16 đạt |
| Trình duyệt: trang quản trị sản phẩm và kho | Đúng, gồm cả thông báo xung đột |

**Chưa kiểm trong đợt này**
- L9 khi bật replica (đồng bộ, backup, failover) sau khi gộp với circuit breaker. Số đo hiện có là của Sơn, 15/12.
- Màn hình đơn hàng và thanh toán: chưa bấm thử trên trình duyệt, mới kiểm API.

## 6. Tiến độ còn cần giải quyết

Người phụ trách là đề xuất theo phần việc đã làm, nhóm chốt lại. Chưa đặt thời hạn.

| Ưu tiên | Việc | Đề xuất |
|---|---|---|
| Cao | Chạy lại `verify_replication.py` và `verify_read_replica.py` với `compose.replication.yaml` trên `main` mới | Sơn |
| Cao | Bấm thử luồng khách trên trình duyệt: đặt hàng, thanh toán giỏ, huỷ đơn, admin đổi trạng thái đơn | ThanhDuy |
| Vừa | L5: đo Kaggle `hotspot` và `stress` (ADR 08/12, mục 6.2) | Sơn |
| Vừa | L6: đo Kaggle (ADR 11/12) | Sơn |
| Vừa | Đo tải lại toàn hệ thống sau khi gộp; các số đo hiện có lấy ở từng nhánh riêng | Cả nhóm |
| Thấp | Thêm cách chạy frontend vào README | ThanhDuy |
| Thấp | L7: xem có bỏ được `idx_orders_user_created_at` và `idx_orders_status_created_at` không, vì gần trùng index mới của V5. `EXPLAIN` hiện vẫn chọn index cũ ở 3/4 truy vấn, nên phải đo trước khi bỏ | Hiếu |
| Thấp | L6: giới hạn số đơn PENDING mỗi khách để tránh giữ hàng ảo | Sơn |
| Thấp | Xoá các nhánh đã merge | Chủ từng nhánh |

## 7. Tham khảo

- L3: `2026-12-10_hieunh_arch_l3-admin-product-inventory.md`
- L7: `2026-12-10_hieunh_perf_l7-order-search-optimization.md`
- L9: `2026-12-15_sonha_db_adr-mysql-replication.md`
