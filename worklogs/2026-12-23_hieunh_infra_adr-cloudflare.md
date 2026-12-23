---
worklog_id: "WL-20261223-HIEUNH-009"
title: "ADR Cloudflare: Turnstile và Tunnel"
date: "2026-12-23"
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
  issue: "Bước 7, 8, 12 của docs/ke-hoach.md; PR #29"
  branch: "docs/adr-flash-sale-cloudflare"
  commits: []
tags:
  - "adr"
  - "turnstile"
  - "cloudflare-tunnel"
  - "security"
---

# ADR: Cloudflare Turnstile và Tunnel

**Trạng thái quyết định:** Chấp nhận, đã có trong `main`, tắt mặc định. Riêng cách xử lý khi Cloudflare không trả lời, nhóm chưa chốt chính thức.

## 1. Vấn đề

- Giới hạn 20 lần đăng nhập mỗi phút tính theo IP. Bot đổi IP liên tục thì né được, và có thể tạo hàng loạt tài khoản để né giới hạn 5 suất Flash Sale.
- Cho khách ngoài Internet vào thì phải có HTTPS, mà nhóm muốn mở ít cổng nhất.

## 2. Quyết định

| Phần | Cách làm |
|---|---|
| Chặn bot | Turnstile ở đăng nhập và đăng ký. Backend hỏi lại Cloudflare trước khi băm mật khẩu |
| Vị trí trong code | Một filter riêng (`HumanCheckFilter`) đứng sau giới hạn theo IP; không sửa `AuthService` |
| Kiểm gì | `success`, `action` (đúng form) và `hostname` (đúng trang của mình) |
| Cloudflare không trả lời sau 2 giây | Đăng nhập: cho qua. Đăng ký: 503, mời thử lại |
| Cho Internet vào | `cloudflared` tự kết nối ra ngoài; máy chủ không mở cổng nào |
| IP thật của khách | Chỉ cổng nội bộ 8088 tin `CF-Connecting-IP`. Cổng 18081 không tin, nên không giả IP được |

Đăng nhập được cho qua vì nhóm xếp sẵn sàng trên bảo mật, và vẫn còn giới hạn theo IP. Đăng ký thì dừng, vì đó là lúc bot dễ tạo tài khoản hàng loạt.

## 3. Phương án không chọn

| Phương án | Vì sao không chọn |
|---|---|
| Chỉ giới hạn theo IP | Bot đổi IP là qua |
| Khóa tài khoản sau vài lần sai | Kẻ xấu khóa được tài khoản của người khác |
| Xác minh ở cả bước đặt hàng | Đã cần tài khoản và có giới hạn theo khách; làm chậm lúc mua Flash Sale |
| Mở cổng 443, tự lo chứng chỉ | Phải mở cổng và tự gia hạn chứng chỉ |
| Bật thử thách cho toàn trang ở Cloudflare | Request API không hiện được trang xác minh, web sẽ hỏng |

## 4. Kiểm chứng

### 4.1 Thời gian một lần hỏi Cloudflare

Đo ngày 23/12 từ trong container backend trên máy Hiếu, mỗi loại 40 lần, bằng khóa thử công khai của Cloudflare.

| Kết nối | p50 | p95 | Lâu nhất |
|---|---:|---:|---:|
| Mở mới | 131 ms | 160 ms | 190 ms |
| Dùng lại | 42 ms | 57 ms | 63 ms |

Đo bằng `curl` với địa chỉ IP cố định, nên chưa gồm thời gian hỏi DNS và thời gian của backend. Mạng khác sẽ cho số khác.
Hạn chờ 2 giây dài hơn p95 khoảng 12 lần. Các số đăng nhập trong REPORT.md đo khi tắt Turnstile, nên **chưa gồm** khoảng này.

### 4.2 Khi không gọi được Cloudflare

Gặp thật trong lúc đo: container không phân giải được tên miền của Cloudflare. Một lần đăng nhập mất 2,4 giây rồi vẫn được xử lý bình thường, đúng thiết kế.
Đăng ký thì sẽ trả 503. Cùng container đó gọi thẳng IP thì được, và container khác dùng DNS `1.1.1.1` thì phân giải được, nên lỗi nằm ở DNS của Docker trên máy.

Sau khi đặt DNS `1.1.1.1` và `8.8.8.8` cho hai backend, mã giả bị Cloudflare từ chối (403) sau 0,05–0,5 giây ở cả đăng nhập và đăng ký. Chưa thử lại bằng người thật.
Cách sửa và lưu ý: [worklog tổng kết](2026-12-23_hieunh_docs_phase2-status-summary.md), mục 5.

### 4.3 Các bài khác

Thiếu mã, mã bịa và `/api/auth/logi%6e` đều bị 403. Đăng ký, đăng nhập, mua hàng qua Internet đều chạy với khóa thật.
Chi tiết: [worklog thử với tài khoản thật](2026-12-23_hieunh_test_cloudflare-real-keys.md).

## 5. Đánh đổi

- Cloudflare giải mã HTTPS, nên về kỹ thuật đọc được nội dung, kể cả mật khẩu.
- Thêm một điểm phụ thuộc: Cloudflare hoặc DNS hỏng thì không đăng ký được, và mỗi lần đăng nhập chậm thêm 2 giây.
- Trong lúc đó bot thử mật khẩu chỉ còn bị giới hạn theo IP.
- Không có tên miền thì phải dùng Quick Tunnel: địa chỉ đổi mỗi lần chạy, mất hẳn khi máy ngủ lâu, và không cấu hình được tường lửa của Cloudflare.

## 6. Khi nào xem lại

- Có tên miền: chuyển sang đường hầm cố định, bật tường lửa và giới hạn tần suất ở Cloudflare.
- `store_human_check_total{result="unavailable"}` tăng thường xuyên: kiểm DNS và mạng trước, rồi mới xem lại hạn chờ.
