# Vấn đề và giải pháp

*Đối chiếu: `main` tại `4b8e01c`, 23/12/2026.*

VĐ-01 đến VĐ-26 có từ cuối Phase 1. VĐ-27 đến VĐ-36 phát hiện trong lúc làm Phase 2.

| Trạng thái | Số vấn đề | Mã |
|---|---:|---|
| Đã xong | 32 | Các mã còn lại |
| Một phần | 3 | VĐ-03, VĐ-04, VĐ-09 |
| Chưa làm | 1 | VĐ-21 |

"Đã xong" nghĩa là code đã ở `main` và có bài kiểm hoặc số đo. Số đo và môi trường đo nằm ở [results.md](results.md).

## 1. Tài khoản: [modules/auth.md](modules/auth.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-02 | Đăng nhập dồn dập, BCrypt chiếm CPU, kéo chậm mua hàng | Tối đa 3 lượt BCrypt cùng lúc (*Bulkhead*) | Quá tải thì đăng nhập chậm hoặc nhận 503 | p50 toàn hệ thống ở 500 user: 150 → 6 ms |
| VĐ-14 | JWT sống 24 giờ, không thu hồi được | Token 15 phút, thu hồi qua Redis (*Revoke access*) | Mỗi request có token hỏi thêm Redis | Token cũ bị từ chối ngay ở cả 2 backend |
| VĐ-15 | Dò mật khẩu không giới hạn | 20 lần/phút mỗi IP và API (*Throttling*) | Nhiều người chung một IP dùng chung hạn mức | Lần thứ 21 nhận 429 |
| VĐ-16 | Khóa ký JWT có giá trị mặc định | Compose và profile `mysql` bắt buộc đặt `JWT_SECRET` | Bản H2 để phát triển vẫn dùng khóa mặc định | Thiếu khóa thì không khởi động |
| VĐ-27 | Đổi `X-Forwarded-For` là né được giới hạn | Lấy IP từ header do Nginx ghi đè | Backend không được mở cổng ra ngoài Nginx | 40 lần thử: 0 → 20 lần bị chặn |
| VĐ-28 | Viết `/api/auth/logi%6e` là né được giới hạn | So đường dẫn đã giải mã | Không | 24 lần thử: trước đó 0 lần bị chặn, nay chặn từ lần 21 |
| VĐ-29 | Bot đổi IP liên tục | Turnstile ở đăng nhập và đăng ký | Phụ thuộc Cloudflare; tắt mặc định | Thiếu mã thì nhận 403 |

## 2. Sản phẩm: [modules/product.md](modules/product.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-01 | Mọi lượt xem đều đọc MySQL | Cache 30 giây cho chi tiết, 10 giây cho danh sách (*Cache-aside*) | Có thể hiện dữ liệu cũ khi Redis vừa hỏng | p95 danh sách ở 400 user: 190 → 56 ms |
| VĐ-09 | Tìm bằng `LIKE '%từ khóa%'` nên không dùng được index | **Một phần:** cache trang kết quả; đơn hàng có thêm 4 index | Từ khóa mới vẫn quét cả bảng | Chưa đo |
| VĐ-11 | Hai admin sửa cùng lúc thì ghi đè nhau, có thể xóa mất số vừa bán | Bắt buộc gửi `version`; `PUT` không sửa tồn kho (*Optimistic concurrency*) | Form mở lâu có thể bị 409, phải mở lại | Một 200, một 409 |
| VĐ-30 | Giá Flash Sale tính ở hai nơi, giỏ và đơn có thể lệch giá | Gom về `PriceCalculator` | Không | Test: giỏ và đơn cùng giá |
| VĐ-31 | Mỗi trang đang mở hỏi danh sách Flash Sale 15 giây một lần, lần nào cũng đọc database | Giữ trong RAM 5 giây | Số suất hiển thị trễ tối đa 5 giây | SQL mỗi lần xem: 1,03 → 0,04 (Kaggle, 3 lượt) |

## 3. Tồn kho: [modules/inventory.md](modules/inventory.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-10 | Lịch sử kho trả về toàn bộ, mỗi lần điều chỉnh lại tải hết | Phân trang, đọc lại đúng một dòng vừa ghi | API trả `items` theo trang, client phải sửa | Tối đa 100 dòng mỗi lần |
| VĐ-36 | Kho lệch thì không ai biết | Job đối soát 4 phép, 5 phút một lần, có cảnh báo | Thêm truy vấn quét bảng | Cố tình làm lệch 1 đơn vị thì cảnh báo bật |

## 4. Giỏ hàng: [modules/cart.md](modules/cart.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-12 | Hai request cùng thêm một món thì một cái lỗi 409; giỏ không giới hạn | Một câu upsert; tối đa 50 loại | SQL riêng của MySQL | 199/200 → 0/200 lượt lỗi |

## 5. Đặt hàng: [modules/order-placement.md](modules/order-placement.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-04 | Một SKU nóng nghẽn vì khóa dòng | **Một phần:** trừ kho bằng một câu `UPDATE` có điều kiện | Khóa vẫn giữ tới khi ghi xong đơn | Không bán vượt, 0 deadlock; **không nhanh hơn** |
| VĐ-06 | Gửi lại sau timeout thì thành hai đơn | `Idempotency-Key` ghi cùng transaction với đơn | Thêm 1 INSERT, 1 UPDATE mỗi đơn | 2,014 → 1,007 đơn/khóa, 0 đơn trùng |
| VĐ-07 | Đặt hàng chờ khóa tới 50 giây | Hạn 5 giây, quá thì hoàn tác và trả 503 (*Fail fast*) | Lúc đông có đơn bị từ chối | 503 sau 5,0 giây |
| VĐ-32 | Một khách giữ hết kho bằng đơn chờ | Tối đa 10 đơn chờ, 5 suất mỗi đợt Flash Sale | Đơn của cùng một khách xử lý lần lượt | 30 đơn cùng lúc: 10 được nhận, 20 bị từ chối |

## 6. Vòng đời đơn: [modules/order-lifecycle.md](modules/order-lifecycle.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-05 | Hủy hai lần cùng lúc thì hoàn kho hai lần | Khóa dòng đơn ngay khi đọc | Lệnh hủy sau phải chờ lệnh trước | Hoàn đúng một lần |
| VĐ-08 | Một trang 20 đơn tốn 22 câu SQL (N+1) | Tải cả trang trong một câu, thêm 4 index | Ghi đơn phải cập nhật thêm index | 22 → tối đa 3 câu |
| VĐ-13 | Hủy lại báo lỗi; admin ghi đè nhau; đơn chờ giữ hàng mãi; không rõ ai đổi | Hủy lại trả 200, `expectedStatus`, job tự hủy, bảng lịch sử | Thêm 1 INSERT mỗi lần đổi | 300/300 đơn quá hạn được hủy, không hoàn kho trùng |
| VĐ-26 | `OrderService` làm cả bốn việc | Tách `OrderStatusService` và `OrderQueryService` | Thêm class | `OrderService` chỉ còn đặt đơn |

## 7. Hạ tầng: [modules/infrastructure.md](modules/infrastructure.md)

| Mã | Vấn đề | Giải pháp | Đánh đổi | Kết quả |
|---|---|---|---|---|
| VĐ-03 | Hệ thống chậm hẳn từ 300–400 user | **Một phần:** cache, bulkhead; có 2 backend nhưng chưa đo sức chứa | Xem từng phần | Mua sắm ở 500 user nhanh hơn 5–13 lần, nhưng sức chứa vẫn 300 user vì đăng nhập |
| VĐ-17 | Một backend chết là mất dịch vụ | 2 backend sau Nginx, trạng thái để ở Redis (*Redundancy*) | Thêm Nginx và Redis phải vận hành | Tắt 1 backend: lỗi 34,09% → 0% |
| VĐ-18 | `/api/health` luôn báo `UP` | Readiness kiểm MySQL chạy nền | Phát hiện chậm thêm tối đa 5 giây; `/api/health` vẫn như cũ | Báo 503 sau 4,1–6,8 giây |
| VĐ-19 | Không có số đo, không dò được request lỗi | Prometheus, Grafana, `X-Request-Id` | CPU backend tăng 6,9–7,5 điểm % | Dò được 20/20 request lỗi |
| VĐ-20 | MySQL chết thì request treo 30 giây | Bốn giới hạn thời gian chờ (*Fail fast*) | Đông khách tranh một SKU thì có 503 | Chậm nhất 60,0 → 4,2 giây |
| VĐ-21 | Chưa có cách cập nhật bản mới mà không gián đoạn | **Chưa làm** | – | – |
| VĐ-22 | Không có backup | Replica, backup lấy từ replica | Thêm một MySQL | Khôi phục trong 3,64 giây, dữ liệu khớp |
| VĐ-23 | Container chạy quyền root | Chạy bằng người dùng `app`, giới hạn bộ nhớ | Không | Có trong `Dockerfile` |
| VĐ-24 | Chỉ đo tới 60 user | Kịch bản tới 1.000 user, 30 phút liên tục, một SKU, gửi lại | Tốn thời gian chạy | Đã đo bản cuối 23/12 |
| VĐ-25 | Package lệch thư mục | Đổi lại cho khớp | Không | 4 class đã sửa |
| VĐ-33 | MySQL, Redis mở cổng trên máy chủ | Chỉ mở một cổng Nginx (*Limit exposure*) | Muốn xem database phải bật `compose.dev.yaml` | Kiểm trong CI |
| VĐ-34 | Redis chết thì request nào cũng chờ hết 500 ms | *Circuit breaker* dùng chung cho cache, token, bộ đếm | Redis sống lại phải đợi khoảng 15 giây | Xem [results.md](results.md#5-chịu-lỗi-và-phục-hồi) |
| VĐ-35 | Nâng replica sai thứ tự làm mất 210 đơn đã báo thành công | Áp dụng hết dữ liệu đã nhận rồi mới nâng | Chuyển chậm thêm một chút | Lần sau mất 0/2.751 đơn |

## 8. Việc còn lại

1. **Đăng nhập là chỗ nghẽn khi đông.** Từ 400 user, p95 vượt 500 ms và có lượt bị trả 503, nên sức chứa chưa tăng.
2. **Một SKU nóng chưa đạt 45 đơn/giây** (đo được 35,3). Muốn tăng phải chia kho thành nhiều phần hoặc dùng hàng đợi.
3. **Flash Sale chưa đo khi nhiều người cùng mua.** Mới đo phần xem danh sách.

Quyết định kiến trúc: [Flash Sale](../worklogs/2026-12-23_hieunh_db_adr-flash-sale.md), [Cloudflare](../worklogs/2026-12-23_hieunh_infra_adr-cloudflare.md).
