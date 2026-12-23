---
worklog_id: "WL-20261223-HIEUNH-001"
title: "Giới hạn mua hàng mỗi khách, tự hủy đơn quá hạn và lấy đúng IP cho giới hạn đăng nhập"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "db"
status: "in-progress"
task_ref:
  issue: "A2, A3 (CART-02, ORDER-06, STATUS-04, RATE-02, RATE-03)"
  branch: "fix/purchase-limits-client-ip"
  commits:
    - "dc65542"
tags:
  - "concurrency"
  - "row-lock"
  - "rate-limit"
  - "flash-sale"
---

# Giới hạn mua hàng mỗi khách và IP thật cho giới hạn đăng nhập

## 1. Tóm tắt

- **Vấn đề:** lượt kiểm thử 22/12 cho thấy một khách giữ được hết kho bằng đơn chưa xác nhận, và né giới hạn đăng nhập bằng cách đổi header.
- **Kết quả:** đã sửa cả hai trên nhánh riêng, CI `test` và `mysql` xanh. **Chưa merge, chưa mở PR.**
- **Tác động:** thêm khóa dòng khách hàng ở đầu transaction đặt hàng. Ảnh hưởng tới hiệu năng chưa đo.

## 2. Mục tiêu & phạm vi

- [x] Chặn một khách giữ hết kho, hết suất Flash Sale, hoặc nhồi giỏ hàng.
- [x] Đơn chờ quá hạn tự hủy và hoàn kho.
- [x] Giới hạn đăng nhập không né được bằng header do khách gửi; áp cả cho đổi mật khẩu.
- Ngoài phạm vi: đo tải, thu hồi token khi Redis chết (REDIS-04, REDIS-05).

## 3. Vấn đề ban đầu

| Mã | Trước khi sửa |
|---|---|
| ORDER-06 | Một khách tạo 30 đơn chờ, giữ hết 30 tồn |
| CART-02 | Giỏ nhận cả 55 loại sản phẩm |
| RATE-02 | 40 lần đăng nhập sai, đổi `X-Forwarded-For` mỗi lần: 0 lần bị 429 |
| RATE-03 | Đổi mật khẩu không bị giới hạn |

## 4. Công việc đã làm

### 4.1 Quyết định và đánh đổi

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Khóa dòng khách hàng ở câu lệnh đầu của transaction; thứ tự khóa: khách → đơn → sản phẩm | Nhiều request cùng lúc của một khách không lách qua được bước đếm | Đơn của cùng một khách xử lý lần lượt; khách khác nhau không chờ nhau ở khóa này |
| Kiểm giới hạn sau khi nhận khóa chống trùng | Gửi lại cùng `Idempotency-Key` vẫn nhận lại đơn cũ dù đã chạm giới hạn | – |
| Lấy IP từ `X-Real-IP` do Nginx đặt, không đọc `X-Forwarded-For` | Khách tự gõ được giá trị đầu của `X-Forwarded-For` | Backend không được mở cổng ra ngoài Nginx |

### 4.2 Cấu hình mới

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ORDER_MAX_PENDING` | 10 | Số đơn chờ xác nhận mỗi khách |
| `FLASH_SALE_MAX_PER_CUSTOMER` | 5 | Số suất mỗi chương trình Flash Sale |
| `CART_MAX_PRODUCTS` | 50 | Số loại sản phẩm trong giỏ |
| `AUTH_CLIENT_IP_HEADER` | trống; Compose đặt `X-Real-IP` | Header chứa IP thật |
| `ORDER_EXPIRY_ENABLED` | Compose đặt `true` | Tự hủy đơn chờ quá 30 phút |

**Lưu ý cho cả nhóm:** lần đầu chạy Compose sau khi merge, mọi đơn PENDING cũ hơn 30 phút sẽ bị hủy và hoàn kho.

## 5. Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| `mvnw verify` ở máy | 290 test, 0 lỗi |
| Frontend / script tải / OpenAPI | 16 / 27 / 8 qua |
| Bỏ khóa dòng khách hàng rồi chạy lại `PurchaseLimitsApiTest` | 2 trên 5 test đỏ, chứng tỏ test bắt được lỗi |
| ORDER-06: 30 đơn gửi đồng thời | 10 lần 201, 20 lần 409 |
| CART-02: thêm 55 loại | 50 được nhận, 5 lần 409 |
| STATUS-04: hạn 10 giây | Tự hủy, tồn về lại 30 |
| RATE-02 / RATE-03 | 20 lần 401 rồi 20 lần 429 / 20 lần 401 rồi 10 lần 429 |

Năm dòng cuối chạy bằng file jar với H2. **Chưa kiểm:** giới hạn IP qua Nginx thật trên Docker; `verify_multi_instance.py` bản đã sửa;
thông lượng sau khi thêm khóa.

## 6. Khó khăn

- [x] Hai test cũ tạo hơn 10 đơn cho một khách nên đỏ: nâng giới hạn riêng cho hai test đó.
- [x] `RedisCircuitBreakerBenchmarkTest` đỏ một lần khi máy bận, chạy riêng qua 3/3. Đây là test đo thời gian nên dễ dao động.
- [x] CI `mysql` đỏ lần đầu do Docker không tải được thư viện từ Maven; chạy lại thì xanh.

## 7. Kế hoạch tiếp theo

- [ ] Mở PR và merge (bước 1 trong `docs/ke-hoach.md`). Người phụ trách: Hiếu.
- [ ] Chạy lại RATE-02 qua Nginx trên Docker (bước 10).
- [ ] Đo lại `hotspot` để biết khóa mới có làm giảm thông lượng không (bước 11).

## 8. Tham khảo

- `docs/kich-ban-kiem-thu.md`, `PurchaseLimitsApiTest`, `AuthRateLimitFilterTest`.
