---
worklog_id: "WL-20261223-HIEUNH-002"
title: "Kịch bản kiểm thử, tải 1000 user, làm rõ yêu cầu và chỉ số, kế hoạch chốt Phase 2"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "docs"
status: "in-progress"
task_ref:
  issue: "A0, PR #24, PR #25"
  branch: "feat/perf-stress-1000, fix/purchase-limits-client-ip"
  commits:
    - "50eaf5a"
    - "fb08688"
tags:
  - "quality-attributes"
  - "metrics"
  - "modifiability"
  - "deployment"
  - "cloudflare"
---

# Kịch bản kiểm thử, yêu cầu, chỉ số và kế hoạch chốt Phase 2

## 1. Tóm tắt

- **Vấn đề:** chỉ số đánh giá có trước khi yêu cầu được viết rõ; việc còn lại nằm rải rác nhiều nơi.
- **Kết quả:** có kịch bản kiểm thử toàn hệ thống, kịch bản tải tới 1000 user, bảng yêu cầu dẫn tới 7 chỉ số, và một kế hoạch 12 bước duy nhất.
- **Tác động:** mỗi chỉ số nay gắn với một yêu cầu. Ngưỡng vẫn là **đề xuất**, nhóm chưa chốt.

## 2. Mục tiêu & phạm vi

- [x] Kịch bản kiểm thử cuối và chạy phần không cần Docker (lượt chạy 22/12, tại `986376f`).
- [x] Kịch bản `stress_1000` (PR #25, đã merge). PR #24 của Sơn (mất MySQL báo lỗi nhanh) đã merge cùng ngày.
- [x] Làm rõ yêu cầu chức năng, phi chức năng, thuộc tính chất lượng, rồi mới chọn chỉ số.
- [x] Đánh giá mức dễ mở rộng, cách deploy và các pattern đang dùng.
- Ngoài phạm vi: thực hiện các bước trong kế hoạch; chạy Kaggle.

## 3. Thuộc tính chất lượng, xếp theo ưu tiên

Đúng dữ liệu > sẵn sàng > hiệu năng > bảo mật. Theo dõi vận hành và dễ sửa hỗ trợ bốn mục trên.

| Mã | Chỉ số | Ngưỡng đề xuất | Đo gần nhất |
|---|---|---|---|
| M5 | Sai lệch dữ liệu | 0 | 0 bán vượt, 0 đơn trùng |
| M1 | Availability | ≥ 99% | 100% ở 300 user |
| M6 | Phát hiện, phục hồi | ≤ 30 giây mỗi loại | Phát hiện chậm nhất 14,3 giây |
| M2 | p95 xem / đặt hàng / đăng nhập ở 300 user | 100 / 200 / 500 ms | 8 và 15 / 47 / 240 ms |
| M3 | Sức chứa | ≥ 300 user | 400 (1 backend) |
| M4 | Đơn/giây trên một SKU nóng | ≥ 45 | 37,8–40,1: **chưa đạt** |
| M7 | Bài kiểm bảo mật không đạt | 0 | 2 trên 11: **chưa đạt** |

## 4. Công việc đã làm

### 4.1 Lỗ hổng tìm thấy khi chạy kịch bản

| Lỗ hổng | Tình trạng |
|---|---|
| Một khách giữ hết kho, né giới hạn đăng nhập | Đã sửa, xem WL-20261223-HIEUNH-001 |
| Mất MySQL thì chờ 30 giây | Đã sửa ở PR #24 (Sơn) |
| Đăng xuất khi Redis chết thì token vẫn dùng được (REDIS-04, 05) | Chưa sửa, bước 9c |

### 4.2 Dễ mở rộng

- **Đạt với hạ tầng:** nghiệp vụ gọi qua 15 interface, 4 luật ArchUnit chạy trong CI. 9 trên 17 PR Phase 2 có sửa backend không đụng service nào.
- **Chưa đạt với luồng đặt hàng:** `OrderService` ôm nhiều việc (5 trên 17 PR phải sửa); giá Flash Sale áp riêng ở giỏ hàng và đặt hàng.
- **Quyết định đề xuất:** gom tính giá, tách tìm đơn. Không thêm Strategy, sự kiện hay interface cho từng service vì chưa có nhu cầu thật.

### 4.3 Deploy

- Đã có Nginx làm reverse proxy và chia tải. Còn thiếu: MySQL và Redis vẫn mở cổng (chỉ localhost), web chưa nằm trong bản deploy,
  chưa có HTTPS, container chạy root.
- Đề xuất: một cổng Nginx cho web và API; Cloudflare Turnstile ở đăng ký, đăng nhập; Cloudflare Tunnel để có HTTPS mà không mở cổng vào.
  Cloudflare tắt mặc định để đo tải vẫn so được với baseline.

## 5. Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| `stress_1000` thử ở máy cá nhân (H2, 1 backend, 45 giây) | 1000 user: availability 94,4%, lỗi chỉ ở đăng nhập (56% trả 503); về 300 user thì hết lỗi |
| 4 câu SQL đối soát dữ liệu trên H2 | 0 với dữ liệu đúng; mỗi câu bắt được loại sai lệch cố tình tạo |
| CI của `main` sau PR #24, #25 | Xanh |

Kết quả `stress_1000` ở máy cá nhân chỉ để thử kịch bản, **không dùng làm số báo cáo**. Chưa chạy trên Kaggle.

## 6. Khó khăn và sai sót

- [x] **Kết luận sai, đã đính chính:** ban đầu cho rằng Nginx sẽ ngắt nhầm backend khi đăng nhập trả 503. Đọc mã nguồn Nginx 1.27 thì 503 của
  POST và PATCH không bị tính là backend hỏng. Giữ nguyên cấu hình, thêm bài kiểm LB-01.
- [ ] Các bài cần Docker (mục 7 của kịch bản) chưa chạy trên bản đã gộp. Mức độ: cao.
- [ ] Tải `stress`, `hotspot`, `retry`, `soak` chưa đo trên bản đã gộp. Mức độ: cao.

## 7. Kế hoạch tiếp theo

- [ ] Làm theo `docs/ke-hoach.md`, bắt đầu từ bước 1 (Hiếu).
- [ ] Nhóm chốt 5 quyết định ở mục 5 của kế hoạch.
- [ ] Việc còn lại theo đề xuất: cache Flash Sale (Duy), giám sát và đối soát (Sơn), thu hồi token (Đăng).

## 8. Tham khảo

- `docs/yeu-cau-va-chi-so.md`, `docs/ke-hoach.md`, `docs/so-do-va-ke-hoach.md`, `docs/kich-ban-kiem-thu.md`.
