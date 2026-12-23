---
worklog_id: "WL-20261223-HIEUNH-003"
title: "Gom tính giá, một cổng duy nhất, xác minh người thật và Cloudflare Tunnel"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "infra"
status: "in-progress"
task_ref:
  issue: "Bước 1, 3–8 của docs/ke-hoach.md; PR #26, #27, #28"
  branch: "refactor/pricing-order-query, feat/single-port-deploy, feat/turnstile"
  commits:
    - "17b84e5"
tags:
  - "modifiability"
  - "reverse-proxy"
  - "turnstile"
  - "rate-limit"
---

# Gom tính giá, một cổng duy nhất, xác minh người thật và Cloudflare Tunnel

## 1. Tóm tắt

- **Vấn đề:** giá áp ở hai nơi; MySQL và Redis mở cổng thừa; web chưa nằm trong bản deploy; bot đổi IP né được giới hạn đăng nhập.
- **Kết quả:** đã làm code cho bước 1 và 3–8 của kế hoạch. Phát hiện và sửa thêm một cách né giới hạn đăng nhập (mục 4.3).
- **Tác động:** máy chủ chỉ còn một cổng. Turnstile và Tunnel tắt mặc định nên CI và đo tải không đổi.

## 2. Mục tiêu & phạm vi

- [x] Bước 1: merge giới hạn mua hàng (PR #26).
- [x] Bước 3, 4: `PriceCalculator`, `OrderQueryService` (PR #27).
- [x] Bước 5, 6: một cổng, header bảo mật, không chạy root (PR #28).
- [x] Bước 7, 8: code Turnstile và cấu hình Tunnel.
- Ngoài phạm vi: tạo tài khoản, tên miền, khóa thật trên Cloudflare; đo tải; bước 9–12.

## 3. Bối cảnh

| Thuộc tính | Trước | Sau |
|---|---|---|
| Dễ mở rộng | Thêm loại giảm giá phải sửa `CartService` và `OrderService` | Sửa `PriceCalculator` |
| Bảo mật: cổng mở trên máy chủ (đều chỉ localhost) | 18081, 3309, 6379; thêm 3310 khi có replica | 18081 |
| Bảo mật: bot nhiều IP | Mỗi IP thử được 20 lần/phút | Mỗi lần thử cần một mã Turnstile mới (khi bật) |

## 4. Công việc đã làm

### 4.1 Quyết định và đánh đổi

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Không dùng Strategy cho giá | Chỉ có một loại giảm giá | Khi có loại thứ hai phải tách thêm ở `PriceCalculator` |
| Kiểm Turnstile trong một filter, không trong `AuthService` | Thêm được mà không sửa service nào | Đường dẫn của hai form được khai ở filter |
| Cloudflare không trả lời: đăng nhập cho qua, đăng ký báo 503 | Sẵn sàng xếp trên bảo mật, vẫn còn giới hạn theo IP | Trong lúc đó bot thử mật khẩu chỉ bị giới hạn theo IP. **Nhóm chưa chốt** |
| Site key đưa cho web lúc chạy qua `/config.json` | Đổi khóa không phải build lại | Thêm một request nhỏ khi mở form |
| Cổng nội bộ 8088 riêng cho Tunnel | Chỉ cổng này được tin `CF-Connecting-IP` | Thêm một file cấu hình Nginx |

### 4.2 File chính

`PriceCalculator`, `OrderQueryService`, `HumanCheckFilter`, `TurnstileVerifier`, `docker/nginx/`, `docker/web.Dockerfile`, `compose.dev.yaml`,
`compose.cloudflare.yaml`, `scripts/verify_edge.py`, `frontend/src/HumanCheck.jsx`.

### 4.3 Lỗ hổng tìm thấy thêm

Bộ lọc giới hạn đăng nhập so URL thô. Viết `/api/auth/logi%6e` thì vẫn tới API đăng nhập nhưng không bị đếm: 24 lần sai liên tiếp, 0 lần 429.
Lỗi có từ trước, cả ở `main`. Đã sửa bằng cách so đường dẫn đã giải mã, và có test cho cả giới hạn đăng nhập lẫn Turnstile.

## 5. Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| CI của PR #26, #27 và nhánh của #28 (MySQL, Redis, 2 backend, Nginx thật) | Xanh |
| `verify_edge.py` trên CI | 7/7 mục đạt |
| Trang web với đúng bộ header mới, mở ở máy | Hiển thị đúng, không lỗi CSP |
| `mvnw verify` ở máy | 300 test, 0 lỗi |
| Web / script Python | 20 / 75 qua |
| Backend bật khóa thử của Cloudflare, không có mã | 403 sau 4–28 ms, không băm mật khẩu |
| Như trên, có mã | 401 vì sai mật khẩu, tức đã qua bước xác minh; tổng 0,88 giây, gồm lần gọi Cloudflare đầu tiên |
| `/api/auth/logi%6e` sau khi sửa | Bị 429 sau 20 lần |
| Chỉ đặt một trong hai khóa | Backend không khởi động |
| Trình duyệt: sai mật khẩu, widget cấp mã mới, đăng nhập lại | Thành công, không lỗi CSP |
| Compose ở máy với khóa Turnstile thật | Thiếu mã, mã bịa và `logi%6e` đều 403; Cloudflare chấp nhận secret key; widget hiện đúng |
| Hiếu tự tích ô xác minh ở form đăng nhập, khóa thật | Qua: `store_human_check_total{result="passed"}` = 1, sau đó 401 vì tài khoản không tồn tại |

**Chưa kiểm:** form đăng ký với khóa thật; đường hầm Cloudflare thật (CF-01, CF-02, CF-04, CF-05); `verify_db_timeouts.py`, replica và giám sát sau khi đổi
Compose; ảnh hưởng tới hiệu năng.

## 6. Khó khăn

- [x] Khóa thử của Cloudflare không trả `action` và trả `hostname` là `example.com`: khi gặp khóa thử thì bỏ qua hai phép so này và ghi cảnh báo.
- [x] Tích ô xác minh trong trình duyệt của app Claude thì Cloudflare báo "Xác minh thất bại". Mở bằng trình duyệt thường thì qua, nên nhiều khả năng trình duyệt kia bị coi là bot.
- [x] Form báo "kiểm tra mạng" cho mọi lỗi và không xóa thông báo khi widget tự thử lại thành công. Nay báo theo nhóm lỗi, kèm mã.

## 7. Kế hoạch tiếp theo

- [ ] Hiếu chạy đường hầm Cloudflare (CF-01, 02, 04, 05).
- [ ] Bước 9: Duy (9a), Sơn (9b), Đăng (9c). Sau đó bước 10 và 11.

## 8. Tham khảo

- `docs/ke-hoach.md`, mục 7 (nguồn Cloudflare).
