# Các chỗ cần sửa trong Đặc tả Store

Đối chiếu ngày 23/12/2026 giữa [Đặc tả Store](https://docs.google.com/document/d/1xJSMMyIZH-bQcznc303Pgg2bISfpnnQMS04c3AmLzeQ/edit) (viết cho Phase 1) và hệ thống ở `main`.
Người có quyền sửa file Google Docs chép cột "Sửa thành" vào đúng mục. **File Google Docs chưa được sửa.**

## 1. Chỗ đặc tả viết khác hệ thống

| Mục | Đang viết | Sửa thành | Vì sao giữ hệ thống |
|---|---|---|---|
| 2.4, 4.2 | Trạng thái `DELIVERED` | `COMPLETED` | Đổi tên phải sửa database, API và giao diện |
| 4.2 | `CANCELED` | `CANCELLED` | Lỗi chính tả |
| 2.2 | Cập nhật nhanh số lượng hàng tồn | Điều chỉnh tồn kho bằng phiếu tăng hoặc giảm, có lý do | Mọi thay đổi kho đều có lịch sử |
| 4.1 | `/api/user/me`, `/api/user/me/password` | `/api/users/me`, `/api/users/me/password` | Lỗi chính tả |
| 4.1 | `PUT /api/products/{id}`: sửa cả số lượng tồn | Sửa tên, mô tả, giá. Phải gửi `version`; sản phẩm đã bị người khác sửa thì trả 409 | Không ghi đè số hàng vừa bán |
| 4.1 | `PATCH /api/products/{id}/stock` | Xóa dòng này; dùng `POST /api/admin/products/{productId}/inventory/adjustments` | Như trên |
| 4.1 | `DELETE /api/products/{id}`: xóa sản phẩm | Ngừng bán (`INACTIVE`), không xóa dữ liệu | Đơn cũ vẫn cần sản phẩm đó |
| 6.6 | Hủy lại hoặc hủy đơn `CONFIRMED`: 409 | Hủy lại đơn đã hủy: 200, không hoàn kho thêm. Hủy đơn `CONFIRMED`: 409 | Khách mất phản hồi rồi bấm lại không bị báo lỗi oan |
| 3.1 | Java 17+ | Java 21 | `pom.xml` |
| 5.2, 5.5, 5.9 | MySQL mở cổng 3309 khi chạy Docker | Mặc định chỉ mở cổng 18081. Cần Workbench thì chạy thêm `compose.dev.yaml` | Mở ít cổng nhất |
| 5.6 | Sáu bảng, Flyway V1/V2 | Mười bảng, Flyway V1–V6 | Xem mục 3 |

## 2. Chức năng cần bổ sung

**Mục 2.1, tài khoản**
- Đăng xuất thiết bị hiện tại hoặc mọi thiết bị.
- Đổi mật khẩu xong thì mọi phiên cũ hết hiệu lực, phải đăng nhập lại.
- Đăng nhập, đăng ký và đổi mật khẩu dùng chung hạn mức 20 lần/phút mỗi IP; vượt thì trả 429.
- Khi bật Turnstile, đăng nhập và đăng ký phải qua bước xác minh người thật.

**Mục 2.3, giỏ hàng**
- Tối đa 50 loại sản phẩm trong giỏ.

**Mục 2.4, đơn hàng**
- Đơn đi theo thứ tự `PENDING → CONFIRMED → SHIPPING → COMPLETED`. Admin hủy được khi chưa giao; khách chỉ hủy được khi `PENDING`.
- Gửi kèm `Idempotency-Key` thì gửi lại không tạo thêm đơn. Cùng khóa nhưng khác nội dung thì trả 422.
- Mỗi khách tối đa 10 đơn đang chờ.
- Khi chạy Docker, đơn chờ quá 30 phút tự hủy và hoàn kho.
- Admin xem được lịch sử trạng thái của từng đơn.

**Mục 2.5 (mới), Flash Sale**
- Admin tạo đợt giảm giá cho một sản phẩm: giá, khung giờ, số suất; và dừng được trước giờ.
- Hai đợt của cùng sản phẩm không trùng giờ. Số suất đã bán không vượt số suất của đợt.
- Mỗi khách mua tối đa 5 suất mỗi đợt. Đơn hủy thì trả lại suất.
- Giá chốt lúc đặt hàng. Tổng tiền khác với số khách đã thấy thì trả 409 để khách xem lại.

## 3. Dòng thêm vào bảng

**Mục 4.1 và 4.2, API**

| Method | Đường dẫn | Quyền | Mục đích |
|---|---|---|---|
| POST | /api/auth/logout | authenticated | Đăng xuất thiết bị hiện tại |
| POST | /api/auth/logout-all | authenticated | Đăng xuất mọi thiết bị |
| GET | /api/flash-sales | public | Xem Flash Sale đang và sắp diễn ra |
| GET | /api/admin/flash-sales | ADMIN | Xem toàn bộ lịch Flash Sale |
| POST | /api/admin/flash-sales | ADMIN | Tạo Flash Sale |
| PATCH | /api/admin/flash-sales/{id}/stop | ADMIN | Dừng Flash Sale |
| GET | /api/admin/orders/{id}/history | ADMIN | Lịch sử trạng thái đơn |
| GET | /api/admin/metrics/redis-circuit-breaker | ADMIN | Trạng thái kết nối Redis |

**Mục 3.3, lược đồ ER**

| Bảng | Lưu gì | Ràng buộc chính |
|---|---|---|
| idempotency_keys | Khóa chống trùng của mỗi lần đặt hàng | Mỗi khách không có hai khóa giống nhau |
| order_status_history | Ai đổi trạng thái đơn, lúc nào, lý do | FK: order_id |
| flash_sales | Giá, khung giờ, số suất, số đã bán | CHECK: 0 ≤ sold ≤ quota; FK: product_id |
| flash_sale_orders | Đơn nào đã lấy bao nhiêu suất | PK kép: (order_id, sale_id) |

## 4. Mục 9 "Các vấn đề hiện tại"

Mục này mô tả hệ thống trước Phase 2. Thêm một câu ở đầu mục: "Tình trạng trước Phase 2; phần đã xử lý xem báo cáo Phase 2."
