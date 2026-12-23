---
worklog_id: "WL-20261223-HIEUNH-008"
title: "ADR Flash Sale: giá và số suất chốt trong transaction đặt hàng"
date: "2026-12-23"
author:
  name: "Nguyễn Hữu Hiếu"
  username: "HuuHieu03"
  student_id: "21020000"
  role: "Backend Architect"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "db"
status: "completed"
task_ref:
  issue: "Bước 12 của docs/ke-hoach.md"
  branch: "docs/adr-flash-sale-cloudflare"
  commits: []
tags:
  - "adr"
  - "flash-sale"
  - "concurrency"
  - "cache"
---

# ADR: Flash Sale

**Trạng thái quyết định:** Chấp nhận, đã có trong `main`. ADR này viết sau khi code đã chạy. Duy làm Flash Sale (migration V6);
giới hạn mỗi khách (PR #26), gom tính giá (PR #27) và cache danh sách (PR #31) thêm vào ngày 23/12.

## 1. Vấn đề

Flash Sale bán một số suất có hạn với giá thấp, trong một khung giờ. Có bốn điều dễ sai:

- Hai người cùng mua suất cuối.
- Khách xem giá ưu đãi, nhưng lúc đặt thì đợt giảm giá đã hết.
- Giỏ hàng và đơn hàng tính ra hai giá khác nhau.
- Trang web hỏi lại danh sách 15 giây một lần, mỗi lần đều đọc MySQL.

## 2. Quyết định

| Phần | Cách làm |
|---|---|
| Lưu trữ | `flash_sales` giữ giá, khung giờ, `quota`, `sold`; `flash_sale_orders` ghi đơn nào đã lấy bao nhiêu suất |
| Chốt suất | Trong transaction đặt hàng: khóa khách, trừ kho (khóa sản phẩm), đọc đợt giảm giá bằng `FOR UPDATE`, rồi tăng `sold` với điều kiện còn đủ suất |
| Lớp chặn cuối | `CHECK (sold <= quota)` trong database |
| Tính giá | Chỉ `PriceCalculator` quyết định giá, giỏ hàng và đặt hàng cùng gọi |
| Giá đổi giữa chừng | Web gửi tổng tiền khách đã thấy; khác với tổng lúc đặt thì trả 409, không tự lấy giá mới |
| Mỗi khách | Tối đa 5 suất một đợt (`FLASH_SALE_MAX_PER_CUSTOMER`). Đơn hủy thì trả lại suất |
| Trùng giờ | Khóa sản phẩm rồi mới kiểm; hai đợt của cùng sản phẩm không được chồng giờ |
| Danh sách công khai | Cache 5 giây trong bộ nhớ từng backend, chỉ để hiển thị. Giỏ hàng và đặt hàng luôn đọc database |

Suất Flash Sale **không giữ chỗ tồn kho**: nó chỉ giới hạn số lượng được bán giá thấp. Kho vẫn do luồng trừ kho chung kiểm.

## 3. Phương án không chọn

| Phương án | Vì sao không chọn |
|---|---|
| Đếm suất bằng Redis | Nhanh hơn, nhưng số suất và đơn nằm ở hai nơi. Redis chết hoặc đơn bị hủy giữa chừng thì phải đối soát. Nhóm xếp đúng dữ liệu trên hiệu năng |
| Hàng đợi đặt hàng | Khách không biết kết quả ngay; đổi cả luồng quan trọng nhất. Tải mục tiêu là 300 người dùng, chưa cần |
| Ghi giá giảm thẳng vào `products.price` | Phải có job đổi giá đúng giờ và đổi lại; job trễ là bán sai giá |
| Strategy cho từng loại giảm giá | Mới có một loại. Có loại thứ hai thì tách ở `PriceCalculator` |

## 4. Kiểm chứng

| Kiểm | Kết quả |
|---|---|
| Hai người tranh suất cuối (`twoBuyersCannotBothGetTheLastDiscount`) | Một người được giá giảm |
| Gửi lại đơn rồi hủy (`retriesAndCancellationApplyQuotaOnceAndPreserveTheOrderPrice`) | Suất trừ một lần, trả một lần; giá trong đơn không đổi |
| Giỏ hàng và đơn cùng giá (`cartAndOrderAgreeOnThePriceOfEveryLine`) | Khớp |
| Câu SQL mỗi lần xem danh sách, trước và sau cache (Kaggle, 3 lượt) | 1,03 → 0,04 ở cả ba lượt |
| Thời gian xem danh sách, p50 (Kaggle, 3 lượt) | 2,4 → 1,2; 3,5 → 2,2; 3,4 → 1,9 ms |

Ba bài kiểm đầu chạy trên H2. **Chưa đo:** nhiều người cùng tranh một Flash Sale trên MySQL. Bài tải `hotspot` mua sản phẩm không giảm giá.

## 5. Đánh đổi

- **Mọi đơn đều thêm một câu đọc giá trong lúc giữ khóa sản phẩm**, kể cả sản phẩm không giảm giá. Đây là nghi vấn làm mua dồn chậm đi trên máy nhanh,
  chưa kiểm chứng: ba lượt đo cho -28%, +19% và +24% (mục 1.5 của [REPORT.md](../performance/REPORT.md)).
- Danh sách có thể cũ tối đa 5 giây: số suất còn lại, và đợt vừa tạo hoặc dừng ở backend kia.
- Giờ bắt đầu và kết thúc theo đồng hồ của backend. Hai backend chạy trên hai máy thì phải đồng bộ giờ.

## 6. Khi nào xem lại

- Có loại giảm giá thứ hai: tách Strategy.
- Cần bán nhanh hơn khoảng 35–57 đơn/giây cho một sản phẩm: tính lại phương án Redis hoặc hàng đợi.
