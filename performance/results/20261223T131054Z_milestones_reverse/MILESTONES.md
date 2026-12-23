# So sánh từng cải tiến trong một session Kaggle

- Bắt đầu: 2026-12-23T13:14:01.929213+00:00; 4 CPU, 31.35 GB RAM; thứ tự: reverse
- Chênh dưới 10% coi như không đổi.

## 400 user

| Mốc | Thêm gì | Khởi động (s) | Request thành công/s | p95 danh sách | p95 đơn của tôi | p95 đặt hàng | p95 đăng nhập | Lỗi % | CPU API ms/request | SQL/request |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | Code Phase 1 | 16.2 | 178.1 | 370 | 380 | 430 | 870 | 0 | 16.72 | 3.14 |
| cache1 | Cache sản phẩm trong bộ nhớ | 16.3 | 182.7 | 200 | 220 | 270 | 740 | 0 | 16.69 | 1.49 |
| atomic | Trừ kho bằng một câu UPDATE | 16.4 | 181.9 | 190 | 210 | 250 | 650 | 0 | 16.61 | 1.57 |
| cache2 | Chỉ xóa cache của sản phẩm vừa đổi | 14.2 | 184.5 | 140 | 170 | 210 | 630 | 0 | 16.05 | 1.06 |
| bulkhead | Giới hạn số lần băm mật khẩu cùng lúc | 14.3 | 185.7 | 45 | 55 | 100 | 730 | 0 | 16.12 | 1.13 |
| idempotency | Chống trùng đơn (Idempotency-Key) | 16.3 | 184.1 | 56 | 78 | 140 | 1000 | 0 | 16.27 | 1.18 |
| redis | Redis dùng chung, thu hồi token, giới hạn đăng nhập | 16.8 | 180.2 | 63 | 73 | 140 | 1800 | 0.03 | 17.14 | 1.28 |
| search | Tối ưu tìm đơn, lịch sử trạng thái, circuit breaker | 16.8 | 184.6 | 56 | 71 | 110 | 1000 | 0 | 16.31 | 1.18 |
| observability | Giám sát, giới hạn chờ database, Flash Sale | 18.8 | 183.1 | 68 | 82 | 150 | 1400 | 0 | 16.29 | 1.25 |
| limits | Giới hạn mua, tính giá một chỗ, Turnstile (tắt khi đo) | 18.9 | 179.7 | 78 | 91 | 160 | 2000 | 0.08 | 17.5 | 1.31 |
| final | Cache Flash Sale, rút gọn số đo | 19 | 178.9 | 66 | 82 | 140 | 2000 | 0.1 | 17.63 | 1.3 |

## 500 user

| Mốc | Request thành công/s | p50 chung | p95 danh sách | p95 đặt hàng | p95 đăng nhập | Lỗi % |
|---|---|---|---|---|---|---|
| baseline | 208.5 | 150 | 570 | 640 | 1300 | 0 |
| cache1 | 219.4 | 80 | 360 | 460 | 960 | 0 |
| atomic | 217.3 | 110 | 380 | 440 | 900 | 0 |
| cache2 | 216 | 110 | 410 | 480 | 990 | 0 |
| bulkhead | 220.8 | 6 | 40 | 80 | 2100 | 0.14 |
| idempotency | 221.9 | 7 | 40 | 84 | 2100 | 0.16 |
| redis | 218.4 | 9 | 60 | 120 | 2100 | 0.34 |
| search | 219.5 | 8 | 45 | 89 | 2100 | 0.12 |
| observability | 219 | 9 | 50 | 100 | 2100 | 0.26 |
| limits | 219.6 | 9 | 45 | 95 | 2100 | 0.19 |
| final | 218.1 | 9 | 41 | 100 | 2100 | 0.36 |

## Mua dồn một sản phẩm và các trang riêng

| Mốc | Đơn/s, 50 người mua 1 SKU | p95 (ms) | Lỗi % | CPU DB ms/đơn | Trang đơn admin p50 (ms) | SQL/trang | Flash Sale p50 (ms) | SQL/lần | Kho lệch |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 78.6 | 680 | 0 | 4.39 | 25 | 22.03 | – | – | 0 |
| cache1 | 77.3 | 690 | 0 | 4.4 | 25 | 22.03 | – | – | 0 |
| atomic | 74.7 | 780 | 0 | 4.68 | 24.6 | 22.03 | – | – | 0 |
| cache2 | 80.2 | 680 | 0 | 4.55 | 24.8 | 22.03 | – | – | 0 |
| bulkhead | 76.7 | 700 | 0 | 4.62 | 25.2 | 22.03 | – | – | 0 |
| idempotency | 72 | 780 | 0 | 5.45 | 25.7 | 22.03 | – | – | 0 |
| redis | 73.2 | 810 | 0 | 5.19 | 24.6 | 22.03 | – | – | 0 |
| search | 74.4 | 720 | 0 | 5.23 | 5.2 | 3.03 | – | – | 0 |
| observability | 61.9 | 960 | 0 | 5.76 | 5.5 | 3.03 | 1.9 | 1.03 | 0 |
| limits | 57.2 | 910 | 0 | 6.24 | 5.7 | 3.03 | 2.4 | 1.03 | 0 |
| final | 56.6 | 1000 | 0 | 6.2 | 5.8 | 3.03 | 1.2 | 0.04 | 0 |
