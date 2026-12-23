---
worklog_id: "WL-20261223-HIEUNH-005"
title: "Cache danh sách Flash Sale, gọn số đo, đối soát dữ liệu"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "performance"
status: "completed"
task_ref:
  issue: "Bước 9a, 9b của docs/ke-hoach.md"
  branch: "feat/flash-sale-list-cache, feat/lean-metrics"
  commits: ["cd35fe8", "6e2c998", "0f4515d"]
tags:
  - "flash-sale"
  - "observability"
  - "data-integrity"
---

# Cache danh sách Flash Sale, gọn số đo, đối soát dữ liệu

## 1. Tóm tắt

- **9a (PR #31):** danh sách Flash Sale công khai giữ trong bộ nhớ 5 giây, nhiều khách mở cùng lúc chỉ tốn một câu SQL.
- **9b:** mỗi backend chỉ xuất số đo có người xem; thêm job đối soát; 11 biểu đồ chính và 6 biểu đồ "Điều tra"; 7 cảnh báo.
- **Chưa đo hiệu năng** của hai bước này. Số so sánh trước và sau nằm ở bước 11.

## 2. Kết quả đo

| Mục | Trước | Sau |
|---|---|---|
| Chuỗi dữ liệu mỗi backend (cùng 180 lượt GET qua Nginx, chia hai backend) | 457 | 126 |
| Dung lượng mỗi lần Prometheus đọc | 73.734 byte | 18.563 byte |
| Biểu đồ | 21 | 11 + 6 thu gọn |
| Cảnh báo | 4 | 7 |

Đối soát trên MySQL với 100.000 đơn, 299.700 dòng hàng, 330.400 dòng lịch sử kho (schema tạm, đã xóa; máy đang build image cùng lúc):
stock 1,1–1,2 s, total 1,4–1,6 s, restore 2,2–5,1 s, quota dưới 0,1 s. Giới hạn mỗi câu là 10 s.

## 3. Đã kiểm

- CI của nhánh 9b xanh (`test`, `mysql`).
- `promtool test rules`: High5xxRate im khi có 0,2 request/giây, bật khi 5% lỗi; SlowBrowsing chỉ bật sau 5 phút; DbPoolExhausted bỏ qua pool `readiness-probe`.
- Chạy thật trên Docker: hai backend đều `up`, mọi truy vấn của dashboard chạy được. Cộng 1 vào tồn kho một sản phẩm thì DataMismatch bật; đã trả lại số cũ.

## 4. Vấn đề gặp phải

- **Lỗi 500 không ai xử lý trước đây không được đếm** nên cảnh báo 5xx không thấy bug. `UnexpectedErrorFilter` đếm bằng code `INTERNAL_ERROR`, không đổi câu trả lời cho khách.
- **Uptime hiện 15%** ở lần chạy đầu: công thức tính cả lúc Prometheus chưa chạy là "chết". Đã sửa: lúc đó không tính.
- **Cổng 3000 bị dự án khác trên máy chiếm** nên Grafana không lên. Đặt `GRAFANA_HOST_PORT` trong `.env`.
- Lần build image đầu thất bại, chưa rõ lý do vì log bị cắt; lần sau thành công. Dockerfile giờ giữ thư viện Maven giữa các lần build.

## 5. Kế hoạch tiếp theo

- [ ] Bước 10: diễn tập trên Docker, gồm replica, `verify_observability.py`, `verify_db_timeouts.py`, LB-01.
- [ ] Bước 11: đo lại trên Kaggle, so với baseline; đo chi phí CPU của giám sát với `APP_METRICS_ENABLED=false`.
