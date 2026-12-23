# So sánh từng cải tiến trong một session Kaggle

- Bắt đầu: 2026-12-23T14:15:41.872054+00:00; 4 CPU, 31.35 GB RAM; thứ tự: forward
- Chênh dưới 10% coi như không đổi.

## 400 user

| Mốc | Thêm gì | Khởi động (s) | Request thành công/s | p95 danh sách | p95 đơn của tôi | p95 đặt hàng | p95 đăng nhập | Lỗi % | CPU API ms/request | SQL/request |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | Code Phase 1 | 18.3 | 162.1 | 660 | 710 | 770 | 1300 | 0 | 19.22 | 3.17 |
| cache1 | Cache sản phẩm trong bộ nhớ | 18.3 | 165.6 | 560 | 630 | 720 | 1300 | 0 | 19.31 | 1.43 |
| atomic | Trừ kho bằng một câu UPDATE | 16.4 | 173.7 | 360 | 430 | 480 | 980 | 0 | 18.12 | 1.51 |
| cache2 | Chỉ xóa cache của sản phẩm vừa đổi | 16.4 | 140.1 | 1300 | 1300 | 1500 | 2300 | 0 | 21.36 | 1.1 |
| bulkhead | Giới hạn số lần băm mật khẩu cùng lúc | 18.4 | 175.6 | 100 | 130 | 190 | 2100 | 0.32 | 17.44 | 1.12 |
| idempotency | Chống trùng đơn (Idempotency-Key) | 20.6 | 175.8 | 130 | 150 | 260 | 2100 | 0.12 | 17.72 | 1.23 |
| redis | Redis dùng chung, thu hồi token, giới hạn đăng nhập | 19 | 173 | 130 | 160 | 210 | 2100 | 0.19 | 18.17 | 1.18 |
| search | Tối ưu tìm đơn, lịch sử trạng thái, circuit breaker | 21 | 172.9 | 140 | 180 | 230 | 2200 | 0.27 | 18.08 | 1.19 |
| observability | Giám sát, giới hạn chờ database, Flash Sale | 32.1 | 169.8 | 170 | 200 | 260 | 2200 | 0.61 | 18.48 | 1.22 |
| limits | Giới hạn mua, tính giá một chỗ, Turnstile (tắt khi đo) | 24.9 | 172.5 | 140 | 170 | 230 | 2200 | 0.38 | 17.97 | 1.29 |
| final | Cache Flash Sale, rút gọn số đo | 22.9 | 171.9 | 150 | 180 | 250 | 2200 | 0.43 | 18.22 | 1.26 |

## 500 user

| Mốc | Request thành công/s | p50 chung | p95 danh sách | p95 đặt hàng | p95 đăng nhập | Lỗi % |
|---|---|---|---|---|---|---|
| baseline | 187.9 | 350 | 830 | 920 | 1500 | 0 |
| cache1 | 205.9 | 160 | 620 | 750 | 1300 | 0 |
| atomic | 196.6 | 230 | 800 | 970 | 1600 | 0 |
| cache2 | 192.8 | 260 | 750 | 1100 | 1600 | 0 |
| bulkhead | 215.7 | 14 | 76 | 130 | 2200 | 0.82 |
| idempotency | 215.2 | 15 | 75 | 140 | 2200 | 0.8 |
| redis | 213.2 | 19 | 100 | 170 | 2200 | 1.25 |
| search | 212.1 | 17 | 76 | 150 | 2200 | 1.26 |
| observability | 212.4 | 19 | 87 | 160 | 2200 | 1 |
| limits | 212.3 | 19 | 100 | 160 | 2200 | 0.9 |
| final | 211.5 | 22 | 100 | 180 | 2200 | 1.11 |

## Mua dồn một sản phẩm và các trang riêng

| Mốc | Đơn/s, 50 người mua 1 SKU | p95 (ms) | Lỗi % | CPU DB ms/đơn | Trang đơn admin p50 (ms) | SQL/trang | Flash Sale p50 (ms) | SQL/lần | Kho lệch |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 35.4 | 1500 | 0 | 7.42 | 37 | 22.03 | – | – | 0 |
| cache1 | 36.5 | 1500 | 0 | 7.31 | 35.1 | 22.03 | – | – | 0 |
| atomic | 35.6 | 1500 | 0 | 7.7 | 34.6 | 22.03 | – | – | 0 |
| cache2 | 34.2 | 1500 | 0 | 7.84 | 38.4 | 22.03 | – | – | 0 |
| bulkhead | 44 | 1200 | 0 | 7.36 | 35.1 | 22.03 | – | – | 0 |
| idempotency | 42.9 | 1300 | 0 | 8.36 | 32.8 | 22.03 | – | – | 0 |
| redis | 42.4 | 1300 | 0 | 8.41 | 35.7 | 22.03 | – | – | 0 |
| search | 42.4 | 1300 | 0 | 8.5 | 8.2 | 3.03 | – | – | 0 |
| observability | 39 | 1400 | 0 | 9.53 | 9.6 | 3.03 | 3.2 | 1.03 | 0 |
| limits | 41.7 | 1300 | 0 | 9.56 | 8.5 | 3.03 | 3.4 | 1.03 | 0 |
| final | 44 | 1300 | 0 | 9.24 | 8.5 | 3.03 | 1.9 | 0.04 | 0 |
