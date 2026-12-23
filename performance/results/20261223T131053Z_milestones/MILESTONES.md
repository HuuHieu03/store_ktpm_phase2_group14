# So sánh từng cải tiến trong một session Kaggle

- Bắt đầu: 2026-12-23T13:14:40.547274+00:00; 4 CPU, 31.35 GB RAM; thứ tự: forward
- Chênh dưới 10% coi như không đổi.

## 400 user

| Mốc | Thêm gì | Khởi động (s) | Request thành công/s | p95 danh sách | p95 đơn của tôi | p95 đặt hàng | p95 đăng nhập | Lỗi % | CPU API ms/request | SQL/request |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | Code Phase 1 | 18.3 | 157.3 | 750 | 850 | 970 | 1400 | 0 | 19.09 | 3.2 |
| cache1 | lỗi: TimeoutError: timed out |
| atomic | Trừ kho bằng một câu UPDATE | 16.3 | 173.5 | 400 | 420 | 550 | 1000 | 0 | 17.95 | 1.57 |
| cache2 | Chỉ xóa cache của sản phẩm vừa đổi | 20.3 | 172 | 390 | 460 | 560 | 1000 | 0 | 18.32 | 1.14 |
| bulkhead | Giới hạn số lần băm mật khẩu cùng lúc | 20.4 | 174.7 | 100 | 150 | 230 | 2100 | 0.22 | 17.59 | 1.11 |
| idempotency | Chống trùng đơn (Idempotency-Key) | 18.3 | 173.5 | 130 | 150 | 250 | 2200 | 0.38 | 17.5 | 1.2 |
| redis | Redis dùng chung, thu hồi token, giới hạn đăng nhập | 19.1 | 167 | 180 | 230 | 300 | 2300 | 0.99 | 18.26 | 1.24 |
| search | Tối ưu tìm đơn, lịch sử trạng thái, circuit breaker | 20.9 | 174.9 | 160 | 190 | 280 | 2100 | 0.08 | 17.44 | 1.18 |
| observability | Giám sát, giới hạn chờ database, Flash Sale | 23 | 174.5 | 180 | 210 | 290 | 2200 | 0.38 | 17.63 | 1.24 |
| limits | Giới hạn mua, tính giá một chỗ, Turnstile (tắt khi đo) | 25.1 | 169.2 | 240 | 280 | 340 | 2200 | 0.48 | 18.24 | 1.28 |
| final | Cache Flash Sale, rút gọn số đo | 23.2 | 166.5 | 220 | 250 | 360 | 2300 | 1.44 | 18.28 | 1.27 |

## 500 user

| Mốc | Request thành công/s | p50 chung | p95 danh sách | p95 đặt hàng | p95 đăng nhập | Lỗi % |
|---|---|---|---|---|---|---|
| baseline | 186.1 | 370 | 880 | 960 | 1400 | 0 |
| cache1 | lỗi: TimeoutError: timed out |
| atomic | 209.7 | 140 | 470 | 560 | 1200 | 0 |
| cache2 | 207.6 | 170 | 520 | 680 | 1200 | 0 |
| bulkhead | 211.5 | 18 | 120 | 240 | 2200 | 1.06 |
| idempotency | 213.5 | 19 | 100 | 180 | 2200 | 0.82 |
| redis | 215.4 | 21 | 100 | 170 | 2200 | 0.54 |
| search | 210.2 | 28 | 120 | 210 | 2200 | 1.42 |
| observability | 210.7 | 26 | 100 | 190 | 2200 | 1.18 |
| limits | 208.4 | 31 | 200 | 340 | 2200 | 1.45 |
| final | 209.8 | 24 | 110 | 190 | 2200 | 1.49 |

## Mua dồn một sản phẩm và các trang riêng

| Mốc | Đơn/s, 50 người mua 1 SKU | p95 (ms) | Lỗi % | CPU DB ms/đơn | Trang đơn admin p50 (ms) | SQL/trang | Flash Sale p50 (ms) | SQL/lần | Kho lệch |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 33.5 | 1700 | 0 | 7.6 | 42.7 | 22.03 | – | – | 0 |
| cache1 | lỗi: TimeoutError: timed out |
| atomic | 37.3 | 1800 | 0 | 7.26 | 41 | 22.03 | – | – | 0 |
| cache2 | 36.7 | 1500 | 0 | 7.29 | 36 | 22.03 | – | – | 0 |
| bulkhead | 37.6 | 1600 | 0 | 8.38 | 34.2 | 22.03 | – | – | 0 |
| idempotency | 41 | 1400 | 0 | 8.54 | 34.8 | 22.03 | – | – | 0 |
| redis | 43.7 | 1300 | 0 | 8.16 | 36.4 | 22.03 | – | – | 0 |
| search | 37.3 | 1400 | 0 | 9.41 | 8.4 | 3.03 | – | – | 0 |
| observability | 37.5 | 1500 | 0 | 9.86 | 9.4 | 3.03 | 3.4 | 1.03 | 0 |
| limits | 38.6 | 1400 | 0 | 9.95 | 9.2 | 3.03 | 3.5 | 1.03 | 0 |
| final | 39.8 | 1300 | 0 | 9.77 | 8.9 | 3.03 | 2.2 | 0.04 | 0 |
