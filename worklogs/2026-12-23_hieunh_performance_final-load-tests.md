---
worklog_id: "WL-20261223-HIEUNH-007"
title: "Đo tải bản cuối và so từng cải tiến trên Kaggle"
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
  issue: "Bước 11 của docs/ke-hoach.md"
  branch: "test/drills-and-milestones"
  commits: []
tags:
  - "kaggle"
  - "benchmark"
  - "milestones"
---

# Đo tải bản cuối và so từng cải tiến trên Kaggle

## 1. Tóm tắt

- **Phạm vi:** bản cuối `20b19d7`, baseline đo lại `98a9ba9`, và 11 phiên bản trong cùng một session. Mười lượt, gồm ba lượt so 11 mốc (A, B, C).
- **Kết quả:** đọc và đặt hàng nhanh hơn nhiều khi tải vượt 300 user. Đăng nhập chậm hơn. Sức chứa vẫn là 300 user, bằng baseline.
- **Số chi tiết:** mục 1.3–1.5 của [REPORT.md](../performance/REPORT.md).

## 2. Kết quả theo bộ chỉ số

| Chỉ số | Bản cuối | Ngưỡng | Kết quả |
|---|---|---|---|
| M1 request thành công, 300 user | 100%, 30 phút | 99% | Đạt |
| M2 p95 xem / đặt hàng / đăng nhập, 300 user | 6–20 / 45–110 / 150–440 ms | 100 / 200 / 500 | Đạt khi đã chạy nóng; đăng nhập 690 ms ngay sau khởi động |
| M3 sức chứa | 300 user | 300 | Đạt, không tăng so với baseline |
| M4 đơn/giây trên một SKU | 35,3 | 45 | **Chưa đạt** |
| M5 đơn trùng, bán vượt, kho lệch | 0 | 0 | Đạt |
| CPU cho giám sát | +6,9–7,5 điểm % | 5 | **Chưa đạt**, trước khi rút gọn là 12–32 |

## 3. Điều cần nhớ khi đọc số

- Máy Kaggle không nhanh như nhau: lượt B và C của `milestones` chậm hơn lượt A khoảng hai lần ở nhiều chỉ số. Chỉ so các phiên bản trong cùng một lượt.
- Mua dồn một SKU, 50 user, baseline → cuối: A -28%, B +19%, C +24%. Kết quả tùy máy, chưa kiểm chứng nguyên nhân.
- Ở lượt C, `cache2` chậm bất thường ở 400 user (p95 danh sách 1.300 ms) dù không có lỗi. Chưa rõ nguyên nhân.
- Ở lượt B, `cache1` hết kết nối database hơn 30 giây nên không có số; A và C không lặp lại. `Caffeine.invalidate` chờ câu nạp đang chạy của cùng khóa, nên có thể tạo ra chờ lẫn nhau; chưa chứng minh đó là nguyên nhân.

## 4. Kế hoạch tiếp theo

- [x] Lấy lượt so 11 mốc thứ ba, cập nhật `cache1` và phần mua dồn.
- [ ] Nhóm quyết định ngưỡng M4: giữ 45 hay hạ.
