# Kịch bản kiểm thử toàn hệ thống

Lượt chạy: 22/12/2026, `main` tại `986376f`. Chưa gồm phần giám sát OBS-01, merge sau lượt này
(PR #21, `main` tại `0d5654f`); phần đó có bài gây lỗi riêng `scripts/verify_observability.py`, 8/8 đạt ngày 22/12.

**Kết quả**

- **Đạt**: chạy lượt này và đúng mong đợi.
- **Lỗ hổng**: chạy lượt này và lỗi xảy ra đúng như dự đoán, cần sửa.
- **CI**: được kiểm ở job `mysql` (MySQL và Redis thật, 2 backend, Nginx), lượt cuối trên `main` xanh.
- **Chưa chạy**: chưa chạy trên bản đã gộp. Số đo cũ, nếu có, ghi kèm ngày.

**Môi trường của lượt này:** 2 backend (18080, 18082) dùng chung một H2, Redis được thay bằng một chương trình giả lập nhỏ,
không có Nginx và MySQL. Kết quả chứng minh logic ứng dụng, không thay cho lần chạy trên Docker ở mục 7.

## 1. Kiểm tra tự động (chạy trước tiên)

| Mã | Lệnh | Mong đợi | Kết quả |
|---|---|---|---|
| AUTO-01 | `.\mvnw.cmd clean verify` | Không lỗi, gồm 4 luật kiến trúc | Đạt: 245 + 2 IT (chạy `verify`, không `clean`) |
| AUTO-02 | `python -m unittest discover -s scripts -p "test_*.py"` | Không lỗi | Đạt: 32 |
| AUTO-03 | `python -m unittest performance.test_report performance.test_failover` | Không lỗi | Đạt: 6 + 4 |
| AUTO-04 | Trong `frontend`: `npm ci`, `node --test tests/catalog.test.js tests/store.test.js`, `npm run build` | Không lỗi | Đạt: 13, build được |
| AUTO-05 | GitHub Actions, job `test` và `mysql` | Xanh | CI |

Trên Windows với Node 20, `npm test` báo không tìm thấy file vì `*.test.js` không được mở rộng; gọi tên file như trên.

## 2. Tài khoản và phân quyền

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| AUTH-01 | Đăng ký ở node 1, gọi `/api/users/me` ở node 2 | 201, rồi 200 | Đạt |
| AUTH-02 | Gọi đơn hàng không token; khách gọi API admin | 401; 403 | Đạt |
| AUTH-03 | Sửa vài ký tự cuối của token | 401 | Đạt |
| AUTH-04 | Admin gọi `/api/cart` | 403 | Đạt |
| AUTH-05 | Đăng xuất ở node 1, dùng lại token ở node 2 | 401 | Đạt |
| AUTH-06 | Đổi mật khẩu ở node 1, dùng token cũ ở node 2 | 401 | Đạt |
| RATE-01 | 25 lần đăng nhập sai từ một IP, chia đều 2 node | 20 lần đầu qua, 5 lần sau 429 | Đạt |
| RATE-02 | 40 lần đăng nhập sai, mỗi lần đổi giá trị đầu của `X-Forwarded-For` | Vẫn bị 429 | Đạt 23/12 (jar, H2): 20 lần 401, 20 lần 429. Trước đó: 0 lần 429 |
| RATE-04 | 24 lần đăng nhập sai qua `/api/auth/logi%6e` | Bị 429 như `/login` | Trước khi sửa 23/12: 24 lần 401, 0 lần 429. Đạt 23/12 (jar, H2) sau khi sửa |
| RATE-03 | 30 lần gọi đổi mật khẩu với mật khẩu hiện tại sai | Bị 429 | Đạt 23/12 (jar, H2): 20 lần 401, 10 lần 429. Trước đó: toàn 401 |

RATE-02 gửi thẳng vào backend header dạng Nginx tạo ra (`$proxy_add_x_forwarded_for` nối IP thật vào sau giá trị client gửi).

## 3. Sản phẩm và kho

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| CACHE-01 | Đọc sản phẩm ở 2 node, sửa giá ở node 1, đọc lại ở node 2 | Thấy giá mới ngay | Đạt |
| L3-01 | Hai admin ở 2 node cùng sửa với cùng `version` | Một 200, một 409 | Đạt |
| STOCK-01 | Cộng mọi biến động kho của một sản phẩm | Bằng tồn hiện tại | Đạt |
| PAGE-01 | `size=101`; `page=-1` | 400 | Đạt |

## 4. Giỏ hàng và đặt hàng

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| CART-01 | Checkout giỏ | 201, giỏ trống | Đạt |
| CART-02 | Thêm 55 loại sản phẩm vào giỏ | Từ loại thứ 51 trả 409 (sheet, V5) | Đạt 23/12 (jar, H2): 50 loại được nhận, 5 loại bị 409. Trước đó: nhận cả 55 |
| CART-03 | Nhiều request cùng thêm một món | Đều 200, không trùng khoá | CI |
| ORDER-01 | 60 đơn đồng thời vào SKU còn 20, qua 2 node | 20 đơn 201, 40 đơn 409, tồn 0 | Đạt |
| ORDER-02 | 4 request đồng thời cùng `Idempotency-Key`, qua 2 node | 1 đơn, trừ kho 1 lần | Đạt |
| ORDER-03 | Cùng key nhưng khác nội dung | 422 | Đạt |
| ORDER-04 | `quantity=0`; `items` rỗng | 400 | Đạt |
| ORDER-05 | Khách B xem và huỷ đơn của khách A | 404 | Đạt |
| ORDER-06 | Một khách tạo 30 đơn PENDING, vét hết 30 tồn | Bị chặn ở một ngưỡng | Đạt 23/12 (jar, H2): gửi đồng thời 30, 10 đơn 201, 20 lần 409. Trước đó: giữ hết kho |

## 5. Vòng đời đơn

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| STATUS-01 | 4 request huỷ đồng thời một đơn, qua 2 node | Đều 200, hoàn kho 1 lần | Đạt |
| STATUS-02 | Admin xác nhận cùng lúc khách huỷ | Một bên thắng, tồn kho khớp trạng thái cuối | Đạt |
| STATUS-03 | PENDING sang SHIPPING hoặc COMPLETED | 409 | Đạt |
| STATUS-04 | Bật `ORDER_EXPIRY_ENABLED=true`, `ORDER_PENDING_TTL=1m`, để đơn PENDING quá hạn | Tự huỷ, hoàn kho 1 lần, lịch sử ghi `SYSTEM` | Đạt 23/12 (jar, H2), TTL 10 s |

## 6. Giao diện

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| UI-01 | Chưa đăng nhập, bấm thêm vào giỏ, rồi đăng ký | Quay lại đúng sản phẩm đang chọn | Đạt |
| UI-02 | Thêm 2 món, thanh toán giỏ | Báo thành công, kho 3 còn 1, giỏ về 0 | Đạt |
| UI-03 | Huỷ đơn vừa đặt | Hỏi xác nhận, đơn "Đã hủy", kho về 3 | Đạt |
| UI-04 | "Mua ngay" từ trang chi tiết | Tạo đơn, trừ kho 1 | Đạt |
| UI-05 | Admin: xác nhận, bắt đầu giao, hoàn tất | Trạng thái đổi đúng từng bước | Đạt |
| UI-06 | Admin sửa sản phẩm bằng form cũ | Báo xung đột, mở lại thì lưu được | Đạt (kiểm trước đó cùng ngày) |
| UI-07 | Lặp UI-02 và UI-05 trên màn hình điện thoại | Dùng được, không vỡ bố cục | Chưa chạy |

## 7. Chịu lỗi

| Mã | Các bước | Mong đợi | Kết quả |
|---|---|---|---|
| REDIS-01 | Tắt Redis, đọc sản phẩm | 200, đọc từ DB | Đạt, chậm nhất 0,6 s |
| REDIS-02 | Xem circuit breaker khi Redis tắt | `OPEN` ở cả 2 node | Đạt |
| REDIS-03 | Đăng nhập và đặt hàng khi Redis tắt | Vẫn chạy | Đạt |
| REDIS-04 | Đăng xuất khi Redis tắt, dùng lại token | 401, hoặc báo đăng xuất chưa xong | **Lỗ hổng, đã chấp nhận 23/12**: trả 204 nhưng token vẫn dùng được, tối đa 15 phút |
| REDIS-05 | Như REDIS-04, đợi Redis sống lại rồi dùng token | 401 | **Lỗ hổng, đã chấp nhận 23/12**: vẫn 200 tới khi token hết hạn |
| REDIS-06 | Sửa giá khi Redis tắt, bật lại Redis, đọc giá | Giá mới | **Lỗ hổng**: còn giá cũ tới khi cache hết hạn (30 s) |
| REDIS-07 | Bật lại Redis, đợi 15 s | Circuit breaker về `CLOSED` | Đạt |
| DB-01 | Tắt database, gọi `/api/health` | Báo không sẵn sàng | **Lỗ hổng** ở `986376f`: vẫn 200 `UP`. Từ PR #21 dùng `/actuator/health/readiness`: trả 503 sau tối đa 4,4 s |
| DB-02 | Tắt database, tìm sản phẩm | Lỗi rõ ràng trong vài giây | **Lỗ hổng** ở `986376f`: 500 `DATABASE_ERROR` sau 30,1 s. Đã sửa ở PR #24: chậm nhất 4,2 s |
| NODE-01 | `verify_multi_instance.py --suites C`: tắt `api-1` khi có tải | Không lỗi | Đạt 23/12: 0 lỗi, 0 s gián đoạn. p95 trong lúc tắt: 2.840 ms, còn 109 ms sau khi sửa Nginx |
| REPL-01 | `verify_replication.py`, rồi thêm `--failover` | Đồng bộ, khôi phục backup, chuyển DB được | Đạt 23/12: checksum khớp, mất 0 đơn; gián đoạn 75,5 s |
| REPL-02 | `verify_read_replica.py` | Dữ liệu cũ không quá 1 s | Đạt 23/12: tối đa 719 ms; tắt replica vẫn đọc được 100/100 |

Chạy phần còn thiếu trên Docker (cần `.env`, xem README). Các script này tắt và bật container, chỉ chạy trên database thử:

```powershell
# Một khách giả đặt 100 đơn, nhiều hơn giới hạn 10 đơn chờ
$env:ORDER_MAX_PENDING = "1000000"
docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
python performance/verify_multi_instance.py --suites A,B,C,D,E
python performance/verify_redis_circuit_breaker.py
python scripts/verify_read_replica.py
python scripts/verify_replication.py
python scripts/verify_replication.py --failover
```

## 8. Tải (Kaggle)

Ngưỡng lấy từ sheet tiến độ, nhóm cần chốt lại. Phải đo trên cùng một commit sau khi ngừng thêm tính năng.

| Mã | Kịch bản | Ngưỡng | Kết quả |
|---|---|---|---|
| LOAD-01 | `stress`, 5 đến 500 user | p95 xem sản phẩm và `/orders/me` không quá 100 ms ở 300 user | Đạt 23/12: xem 20 ms, `/orders/me` 33 ms ở 300 user |
| LOAD-02 | `hotspot`, 10 đến 200 user | Không bán vượt tồn, ít nhất 45 đơn/s | Kho đúng, **chưa đạt** 45 đơn/s: 35,3 với 100 user (23/12) |
| LOAD-03 | `retry`, 50 user | Không có đơn trùng | Đạt 23/12: 0 đơn trùng trên 3.161 lần mua |
| LOAD-04 | `soak`, 300 user trong 30 phút | Không lỗi, bộ nhớ và độ trễ không tăng dần | Đạt 23/12: 267.287 request, 0 lỗi, bộ nhớ 657 MB |
| LOAD-05 | `stress_1000`: 300 đến 1000 user, rồi về lại 300 | Tìm mức user cao nhất còn đạt; `recover_300` có p95 tương đương `stress_300`, không phải khởi động lại | Đạt 23/12: 300 user không lỗi (đăng nhập 690 ms khi vừa khởi động, 270 ms khi đã chạy nóng); 1000 user 94,67% thành công, lỗi chỉ ở đăng nhập; `recover_300` hết lỗi, nhanh hơn `stress_300` |

## 9. Điều kiện để chốt bản nộp

1. Mục 1 xanh trên đúng commit nộp.
2. Mục 2 đến 6 không còn dòng sai; lỗ hổng nào chấp nhận thì ghi lý do vào báo cáo.
3. Mục 7 chạy hết trên Docker với MySQL và Redis thật.
4. LOAD-01 đến LOAD-05 có bảng trước/sau trong `performance/REPORT.md`.
