---
worklog_id: "WL-20261223-HIEUNH-010"
title: "Tổng kết Phase 2 tới hết ngày 23/12: đã xong, chưa đạt, còn lại"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "docs"
status: "completed"
task_ref:
  issue: "Bước 10–12 của docs/ke-hoach.md"
  branch: "docs/adr-flash-sale-cloudflare"
  commits: []
tags:
  - "status"
  - "handover"
---

# Tổng kết Phase 2 tới hết ngày 23/12

## 1. Tóm tắt

- **Code trong kế hoạch đã xong**, trừ bước 9c nhóm đã chốt không làm. Từ đây chỉ sửa lỗi; sửa code chạy thì phải đo lại bản cuối.
- **Đo tải đã xong.** Xem hàng và đặt hàng nhanh hơn nhiều khi đông khách, đăng nhập chậm hơn, sức chứa vẫn 300 người dùng.
- **Còn lại chủ yếu là tài liệu và báo cáo** (mục 4).

## 2. Việc đã xong ngày 23/12

| Việc | Ở đâu |
|---|---|
| Giới hạn mua hàng, lấy đúng IP của khách | PR #26 |
| Gom tính giá, tách phần đọc đơn | PR #27 |
| Một cổng duy nhất, container không chạy root | PR #28 |
| Turnstile, Cloudflare Tunnel; thử với tài khoản thật | PR #29, #30, [ADR](2026-12-23_hieunh_infra_adr-cloudflare.md) |
| Cache danh sách Flash Sale | PR #31, [ADR](2026-12-23_hieunh_db_adr-flash-sale.md) |
| Rút gọn giám sát, đối soát dữ liệu | PR #32 |
| Nginx bỏ qua backend chết sau 1 giây; diễn tập sự cố | PR #33, [worklog](2026-12-23_hieunh_test_failure-drills.md) |
| Đo bản cuối và ba lượt so 11 mốc | PR #33, #34, [worklog](2026-12-23_hieunh_performance_final-load-tests.md) |
| Nội dung sửa đặc tả, sửa hai mô tả API sai | [dac-ta-sua-doi.md](../docs/dac-ta-sua-doi.md) |

## 3. Chưa đạt ngưỡng, phải ghi vào báo cáo

| Mục | Đo được | Ngưỡng | Hướng xử lý |
|---|---|---|---|
| Đơn/giây trên một sản phẩm | 35,3 với 100 người mua | 45 | Nhóm chốt giữ hay hạ ngưỡng |
| CPU cho giám sát | +6,9–7,5 điểm % | 5 | Đề xuất chấp nhận: p95 không đổi |
| Backend chết chạy lại được | 35–45 giây | 30 | Khách không bị lỗi vì còn backend kia; phần lớn do máy |
| Chuyển sang MySQL dự phòng | 75,5 giây | 30 | Làm tay, ghi vào hạn chế |
| Đăng xuất khi Redis chết | Token cũ dùng được tối đa 15 phút | – | Đã chấp nhận |

Chưa rõ nguyên nhân: `cache1` hết kết nối database ở lượt đo B, `cache2` chậm bất thường ở lượt C. Cả hai không lặp lại ở lượt khác.

## 4. Còn lại

- [ ] Merge PR #35 (Sơn viết lại README và tài liệu). Dòng 105 của `docs/results.md` cần thêm lượt đo thứ ba: mua dồn +24%.
- [ ] Người có quyền sửa file đặc tả chép nội dung từ [dac-ta-sua-doi.md](../docs/dac-ta-sua-doi.md) vào.
- [ ] Thử giao diện trên điện thoại (UI-07).
- [ ] Nhóm chốt ngưỡng đơn/giây, và việc cho đăng nhập qua khi Cloudflare không trả lời.
- [ ] Viết phần chữ của báo cáo, cập nhật sheet tiến độ.
- [ ] Điền mã sinh viên và thời gian làm thật vào các worklog (đang để `21020000` và "Chưa ghi nhận").

## 5. Lưu ý khi chạy và demo

- **Lỗi DNS của Docker (gặp 23/12 trên máy Hiếu):** container không phân giải được tên miền ngoài Internet. Khi bật Turnstile, đăng nhập chậm thêm 2 giây và đăng ký
  trả 503. Kiểm bằng lệnh `docker compose exec api-1 getent hosts challenges.cloudflare.com`; không in ra gì là bị lỗi.
  Cách sửa: thêm `"dns": ["1.1.1.1", "8.8.8.8"]` ở Docker Desktop, Settings, Docker Engine. Máy Hiếu đang dùng `compose.local.yaml` (không commit) đặt DNS riêng cho hai backend;
  đường hầm Cloudflare chưa được sửa.
- Sau khi tạo lại container backend, chạy `docker compose exec nginx nginx -s reload` để Nginx nhận địa chỉ mới.
- Máy Hiếu cần build lại Nginx để có bản sửa của PR #33.
- Để hệ thống chạy vài phút trước khi demo: ngay sau khởi động, p95 đăng nhập là 690 ms.
- Docker 3 GB RAM chỉ đủ chạy một hệ thống mỗi lúc.
- Quick Tunnel mất địa chỉ khi máy ngủ lâu. Tắt chế độ ngủ và tạo đường hầm ngay trước giờ demo.
