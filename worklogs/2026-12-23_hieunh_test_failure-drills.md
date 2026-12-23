---
worklog_id: "WL-20261223-HIEUNH-006"
title: "Diễn tập sự cố trên bản đã gộp"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "test"
status: "in-progress"
task_ref:
  issue: "Bước 10 của docs/ke-hoach.md"
  branch: "test/drills-and-milestones"
  commits: []
tags:
  - "failover"
  - "nginx"
  - "observability"
---

# Diễn tập sự cố trên bản đã gộp

## 1. Tóm tắt

- **Phạm vi:** `main` tại `20b19d7`, chạy trên bản sao riêng (project, database, mật khẩu riêng; Turnstile tắt). PR #30, #31, #32 đã merge.
- **Kết quả:** phần lớn bài đạt. Tìm ra và sửa một điểm yếu ở Nginx. Hai mục thời gian phục hồi chưa đạt ngưỡng 30 s.
- **Điều kiện máy:** Docker chỉ có 3 GB RAM trên máy cá nhân đang chạy việc khác. Không so trực tiếp thời gian dưới đây với số 13–22/12.

## 2. Kết quả

| Kịch bản | Kết quả | Số đo |
|---|---|---|
| Tắt MySQL rồi bật lại | Đạt | Báo không sẵn sàng sau 5,7–7,7 s; sẵn sàng lại 0,7–3,2 s sau khi MySQL chạy |
| Tắt Redis | Đạt | Vẫn sẵn sàng, đọc sản phẩm 30/30 thành công |
| Treo Redis khi có tải | Đạt | 0% lỗi; 238 xuống 114 request/s; circuit breaker mở rồi đóng lại |
| 4 cảnh báo sự cố | Đạt | Chậm nhất 23,5 s (hạn 30 s) |
| Đăng nhập dồn dập (LB-01) | Đạt | 153 lượt 503; 2.374 lượt xem sản phẩm đều 200; Nginx không ngắt backend |
| Tắt 1 trong 2 backend | Đạt, trừ thời gian phục hồi | 0 lỗi; backend chạy lại sau 35–45 s, ngưỡng 30 s; xem mục 3 |
| Truy vấn lúc rảnh, 5 phút | Đạt sát ngưỡng | 29/phút, hạn 30. Có thêm job đối soát từ bước 9b |
| Sao lưu, đồng bộ replica | Đạt | Checksum trùng khớp |
| Mất hẳn MySQL chính, chuyển sang replica | **Chưa đạt thời gian** | Mất 0 đơn đã xác nhận; gián đoạn 75,5 s, ngưỡng 30 s (15/12: 26 s) |
| Đọc từ replica | Đạt | 401/401 câu đọc vào replica; giá mới thấy sau tối đa 32 ms, 719 ms khi replica ngừng cập nhật (hạn 1 s); tắt replica: 100/100 lượt đọc thành công |
| Tắt MySQL khi có tải (`kill`) | Đạt | Báo lỗi sau tối đa 3,0 s; phục vụ lại 8,3–8,8 s sau khi MySQL chạy |
| Treo MySQL khi có tải (`pause`) | Đạt | p95 2,9 s, lâu nhất 15,0 s (hạn 20 s); phục vụ lại sau 1,4–1,9 s |
| Đơn phải chờ khóa (`lock`) | Đạt | Trả 503 sau 4,9 s |
| Gửi lại đơn sau 20 lần treo (`replay`) | Đạt | 320 khóa, 320 đơn; 6 đơn đã lưu dù khách nhận lỗi, gửi lại không tạo đơn mới |
| Cache còn sau khi khởi động lại cả hai backend | Chưa kết luận | 5 khóa còn 4; có thể do khóa hết hạn |

Bốn bài MySQL (`kill`, `pause`, `lock`, `replay`) là lượt chạy lại, khi chỉ có một hệ thống trên Docker. Lượt đầu chạy cùng lúc với cửa hàng trên 3 GB RAM, Docker bị treo và
cả bốn không đạt: ở bài `kill`, 122 trên 2.400 lượt đọc chờ quá 5 s, lâu nhất 6,5 s. Máy thiếu RAM thì thời gian báo lỗi có thể vượt hạn.

## 3. Điểm yếu đã sửa

Container bị tắt thì im lặng chứ không từ chối kết nối, nên Nginx đợi hết 3 s mới sang backend kia, và mỗi tiến trình Nginx phải tự phát hiện riêng.
Đã thêm `zone backend 64k` (các tiến trình chia sẻ trạng thái) và giảm `proxy_connect_timeout` xuống 1 s.

| Tắt `api-1` khi có 8 luồng gọi | Trước | Sau |
|---|---:|---:|
| Lỗi | 0 | 0 |
| p95 trong lúc tắt | 2.840 ms | 109 ms |
| Lâu nhất trong lúc tắt | 2.870 ms | 952 ms |

## 4. Kế hoạch tiếp theo

- [x] Chạy lại bài đọc từ replica (script cũ thiếu `version` khi đổi giá, đã sửa).
- [x] Chạy thử `milestones` trên Linux với mốc đầu và mốc cuối, tải nhỏ: chạy trọn, kho không lệch.
- [x] Backend khởi động mất khoảng 43 s: phần lớn do máy. Trên Kaggle bản cuối mất 19–23 s, lâu hơn baseline 3–5 s.
- [x] Đo hiệu năng trên Kaggle (WL-20261223-HIEUNH-007), gồm kịch bản mới `milestones`: 11 mốc trong một session.
