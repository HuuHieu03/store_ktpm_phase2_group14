---
worklog_id: "WL-20261223-HIEUNH-004"
title: "Thử Turnstile và Cloudflare Tunnel với tài khoản thật"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "test"
status: "completed"
task_ref:
  issue: "Bước 7, 8 của docs/ke-hoach.md; tiếp theo PR #29"
  branch: "docs/cloudflare-results"
  commits: []
tags:
  - "turnstile"
  - "cloudflare-tunnel"
  - "security"
---

# Thử Turnstile và Cloudflare Tunnel với tài khoản thật

## 1. Tóm tắt

- **Mục tiêu:** kiểm phần bước 7 và 8 mà test tự động không kiểm được, vì cần tài khoản Cloudflare và người thật.
- **Kết quả:** đăng nhập, đăng ký và mua hàng qua Internet đều chạy. CF-02 mới đạt một phần, CF-05 không đạt với Quick Tunnel.
- **Môi trường:** Docker Desktop trên máy Hiếu, 2 backend, `main` tại `98dccc7`, Quick Tunnel không có tên miền.

## 2. Kết quả

| Bài | Cách thử | Kết quả |
|---|---|---|
| Turnstile, đăng nhập và đăng ký | Người thật tích ô xác minh, khóa thật | Đạt: đăng nhập 200, đăng ký 201 |
| Turnstile, thiếu mã / mã bịa / `logi%6e` | curl | Đạt: đều 403 |
| CF-01 | Hiếu đăng ký và đặt hàng qua địa chỉ `trycloudflare.com` | Đạt: có HTTPS, đơn 1 `PENDING` trong MySQL |
| CF-02 | 24 lần đăng nhập từ một máy qua đường hầm | **Đạt một phần**: 4 lần bị 429; cổng localhost cùng lúc không bị. Nginx thấy hai mạng khác nhau là hai IP. Chưa thử mạng thứ hai đúng lúc mạng thứ nhất bị chặn; CI đã kiểm với IP giả lập |
| CF-03 | `verify_edge.py` trong CI | Đạt |
| CF-04 | Gọi 7 cổng qua địa chỉ LAN, từ chính máy đó | Đạt: không cổng nào trả lời; chỉ có `127.0.0.1:18081` đang nghe. Đối chứng: cổng 80 của dự án khác trả lời |
| CF-05 | Dừng `cloudflared` | Localhost vẫn 200, địa chỉ ngoài 530. **Quick Tunnel không tự nối lại** sau khi máy ngủ hơn một giờ |

## 3. Vấn đề gặp phải

- **Địa chỉ biến mất sau khi máy ngủ** (12:46–13:59): Cloudflare trả "Tunnel not found". Container vẫn hiện đang chạy, nên không nhìn Docker mà
  biết được. Phải tạo đường hầm mới, rồi khai lại địa chỉ ở widget và `TURNSTILE_HOSTNAMES`.
- **Trình duyệt trong app Claude không qua được Turnstile**, Edge thì qua. Khi thử phải dùng trình duyệt thường.

## 4. Kế hoạch tiếp theo

- [ ] Khi demo: tắt chế độ ngủ, bật đường hầm ngay trước giờ, có sẵn bản localhost để dự phòng.
- [ ] Nếu có tên miền: thử lại CF-05 với đường hầm cố định, và cấu hình WAF cùng giới hạn tần suất ở Cloudflare (Quick Tunnel không có).
- [ ] Bước 9a, 9b, 10, 11. Bước 9c tạm không làm: đăng xuất khi Redis chết được ghi vào hạn chế đã biết. Bộ chỉ số đã chốt: M1–M7 trong `docs/yeu-cau-va-chi-so.md`.
