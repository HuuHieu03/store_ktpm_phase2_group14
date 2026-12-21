---
worklog_id: "WL-20261221-SONHA-001"
title: "ADR L4: Thêm/sửa sản phẩm trong giỏ bằng một câu upsert, hết lỗi 409 khi gửi đồng thời"
date: "2026-12-21"
author:
  name: "Hà Xuân Sơn"
  username: "Sonha"
  student_id: "Chưa ghi nhận"
  role: "Developer"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "db"
status: "completed"
task_ref:
  issue: "L4 Race condition giỏ hàng (VĐ-12, tài liệu tổng hợp 21/12)"
  branch: "fix/l4-cart-upsert"
  commits:
    - "xem PR của nhánh fix/l4-cart-upsert"
tags:
  - "adr"
  - "concurrency"
  - "atomic-operation"
  - "cart"
---

# ADR L4: Upsert cho giỏ hàng

**Trạng thái quyết định:** Chấp nhận. Đã kiểm trên H2 (test tự động) và MySQL 8.4 với 2 backend sau Nginx.

## 1. Vấn đề

`PUT /api/cart/items/{productId}` đặt số lượng một sản phẩm trong giỏ. `JdbcCartStore.put()` làm theo kiểu **kiểm rồi
mới làm** (check-then-act): `SELECT COUNT(*)` không khoá, rồi `UPDATE` hoặc `INSERT`. Hai request cùng khách, cùng sản
phẩm chưa có trong giỏ, đến cùng lúc thì cả hai đếm ra 0 và cùng `INSERT`; khoá chính `(user_id, product_id)` chặn dòng
thứ hai, khách nhận **409 `DATA_CONFLICT`** cho một thao tác hợp lệ. Dữ liệu không sai, nhưng trái với tài liệu API
("`PUT` giỏ bản chất idempotent"). Từ khi có frontend, bấm nhanh 2 lần là gặp.

## 2. Quyết định

Thay hai câu bằng **một câu ghi nguyên tử**:

```sql
INSERT INTO cart_items(user_id, product_id, quantity) VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE quantity = ?, updated_at = CURRENT_TIMESTAMP
```

- Chưa có dòng thì chèn; đã có thì cập nhật đúng dòng đó. "Đã có chưa" và "ghi" nằm trong một câu, MySQL khoá theo khoá
  chính ngay trong lúc chạy: request đến sau **chờ** rồi cập nhật thay vì lỗi.
- Vẫn **đặt lại** số lượng (`quantity = ?`), không cộng dồn (BR-CART-1).
- Số lượng truyền 2 lần bằng tham số thay vì `VALUES(quantity)`: MySQL 8.0.20+ coi `VALUES()` ở đây là cách cũ, còn cú pháp
  mới (`AS new`) thì H2 không hiểu.
- Chỉ đổi adapter `JdbcCartStore`; port `CartStore`, `CartService`, API, schema giữ nguyên.

| Phương án | Vì sao không chọn |
|---|---|
| `SELECT … FOR UPDATE` trước khi ghi | Dòng chưa có thì không có gì để khoá; phải dựa vào gap lock, khó hiểu, H2 không giống |
| Bắt lỗi trùng khoá rồi `UPDATE` ở Java | Thêm nhánh xử lý lỗi; một số DB không cho dùng tiếp transaction sau lỗi |
| Retry cả request | Che lỗi chứ không bỏ nguyên nhân |

**Quan hệ với CQRS:** câu upsert là một command thuần, không đọc rồi đoán ở phía ứng dụng. Code cũ trộn một lần đọc
(`COUNT`) vào giữa command, chính chỗ đó sinh race. Kiểm tồn kho trước khi ghi vẫn đọc sản phẩm trên DB chính trong cùng
transaction (không qua cache hay replica). Giỏ hàng không có mô hình đọc riêng; `PUT` trả lại cả giỏ (command trả dữ liệu)
là cách REST thông dụng, giữ để không đổi hợp đồng API.

## 3. Kiểm chứng

| Kiểm | Trước khi sửa | Sau khi sửa |
|---|---|---|
| MySQL 8.4, 2 BE + Nginx: 200 lượt gửi đồng thời 2 `PUT` cho sản phẩm chưa có trong giỏ (`verify_mysql.py --exercise-cart-put-concurrently`) | **199/200 lượt** có một request 409 | **200/200 lượt** cả hai 200, giỏ 1 dòng |
| H2: `CartConcurrencyTest`, 2 luồng × 50 lượt | Đỏ (`DuplicateKeyException`) | Xanh |
| MySQL: một phiên giữ khoá giỏ (như lúc checkout) 4 s, gửi `PUT` sản phẩm mới | — | `PUT` chờ 3,1 s rồi 200 |
| MySQL: 50 lượt checkout và `PUT` song song | — | 0 lượt sai, 0 lỗi 5xx, không deadlock; 4 lượt sản phẩm mới vào đơn, 46 lượt nằm lại giỏ mới |
| `mvn clean verify` | — | 206 test xanh, ArchUnit xanh |

Bước `--exercise-cart-put-concurrently` (50 lượt) được thêm vào job MySQL của CI.

## 4. Đánh đổi

- Dùng cú pháp riêng của MySQL (`ON DUPLICATE KEY UPDATE`); dự án chỉ chạy MySQL và H2 chế độ MySQL, adapter là nơi đúng để
  giữ SQL riêng của DB.
- Không còn phân biệt "thêm mới" và "sửa" trong một lần gọi; hiện không luồng nào cần.
- Hai `PUT` khác số lượng gửi cùng lúc thì số lượng cuối là của request commit sau: đúng nghĩa "đặt số lượng".

## 5. Phát hiện thêm khi làm

- **Bước kiểm sẵn sàng của `scripts/verify_mysql.py` luôn dừng** từ PR #8: profile `mysql` cố ý ẩn OpenAPI (401) nhưng
  script đòi 200. Đã sửa để chấp nhận 401/403/404 (chỉ lỗi 5xx mới coi là hỏng).
- **Trước PR này, CI chưa có lượt chạy nào** trên GitHub Actions (0 lượt), dù workflow bật cho push và pull request, nên
  lỗi trên không ai thấy. Lượt chạy đầu tiên của repo là lần push nhánh `fix/l4-cart-upsert`.
- **Lượt CI đầu tiên đỏ ở job MySQL, không do L4:** CI đặt `BOOTSTRAP_ADMIN_*` cho cả 2 BE; hai BE cùng thấy bảng `users`
  trống, cùng tạo admin, BE thua tắt vì `Duplicate entry … for key 'users.email'` (tái hiện được ở local). Sửa trong
  `compose.yaml`: chỉ `api-1` nhận `BOOTSTRAP_ADMIN_*`. Bước in log khi CI lỗi cũng gọi nhầm service `api` (đã đổi thành
  `api-1`, `api-2` từ PR #9) nên không in được log API; đã sửa. Chạy lại đủ các bước job MySQL ở local: đều qua, DB có
  đúng 1 admin.
