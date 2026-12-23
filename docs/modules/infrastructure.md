# Hạ tầng

*Đối chiếu: `main` tại `4b8e01c`, 23/12/2026. Thuộc tính: sẵn sàng, phục hồi, bảo mật, quan sát được. Yêu cầu: NFR-07 đến 11, 21 đến 23, 26.*

## 1. Kiến trúc

Sơ đồ triển khai đầy đủ: [architecture.md](../architecture.md#1-trước-và-sau-cải-tiến). Khi một thành phần hỏng:

```mermaid
flowchart TD
    N["Nginx"] -- "một backend hỏng" --> N2["Gửi sang backend còn lại"]
    R["Redis"] -- "lỗi 5 lần liên tiếp" --> R2["Circuit breaker mở 15 giây<br/>đọc MySQL, đếm tại chỗ"]
    M["MySQL chính"] -- "chết hoặc treo" --> M2["Báo lỗi sớm<br/>thay vì chờ 30 giây"]
    M -- "mất hẳn" --> M3["Nâng replica bằng tay"]
    C["Cloudflare Turnstile"] -- "không trả lời" --> C2["Vẫn đăng nhập được<br/>đăng ký tạm dừng"]
```

- Nginx là cổng duy nhất, chỉ mở ở `127.0.0.1:18081`. MySQL, Redis và cổng quản trị 8081 chỉ dùng trong mạng Docker.
- Nginx không tự gửi lại request `POST`. Khách gửi lại an toàn nhờ [Idempotency-Key](order-placement.md).
- Readiness chỉ phụ thuộc MySQL. Redis chết thì backend vẫn chạy được, nên không bị coi là hỏng.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-17: một backend chết là mất dịch vụ | Nginx và 2 backend, trạng thái chung để ở Redis | Redundancy, Gateway Routing |
| VĐ-34: Redis chết thì request nào cũng chờ hết 500 ms | Lỗi 5 lần thì bỏ qua Redis 15 giây, rồi thử lại | Circuit breaker |
| VĐ-20: MySQL chết thì request treo 30 giây trở lên | Bốn giới hạn: chờ pool 3 giây, mở kết nối 2 giây, một câu SQL 10 giây, ghi đơn 5 giây | Fail fast |
| VĐ-22: không có backup, một MySQL | Replica chép liên tục; backup định kỳ lấy từ replica, giữ 7 bản | Warm spare, Backup / restore |
| VĐ-35: nâng replica sai thứ tự làm mất đơn | Ngừng nhận, áp dụng hết dữ liệu đã nhận, rồi mới nâng | Failover thủ công có quy trình |
| VĐ-18: health luôn báo `UP` | Kiểm MySQL chạy nền 5 giây một lần, trả kết quả ở `/actuator/health/readiness` | Health Endpoint Monitoring |
| VĐ-19: không có số đo, không dò được request lỗi | Prometheus, Grafana, 7 cảnh báo; Nginx gắn `X-Request-Id` cho mọi request | Monitor, Correlation ID |
| VĐ-33: MySQL và Redis mở cổng trên máy chủ | Chỉ mở cổng web | Limit exposure |
| VĐ-23: container chạy quyền root | Người dùng `app`, giới hạn bộ nhớ từng service | Least privilege |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| Tự động chuyển database | Cần ít nhất 3 node và công cụ điều phối; quá quy mô một cửa hàng |
| Chép bán đồng bộ | Mỗi lần ghi phải chờ replica xác nhận, làm chậm đặt hàng |
| Đưa Redis vào readiness | Redis chết thì cả 2 backend cùng bị coi là hỏng dù vẫn phục vụ được |
| Circuit breaker cho MySQL | Báo lỗi sớm đã đủ giữ hệ thống ổn định |
| Chờ pool 5 giây thay vì 3 | Ít từ chối đơn hơn, nhưng mọi request chờ lâu hơn khi MySQL chết |

## 3. Trade-off

| Được | Mất |
|---|---|
| Tắt một backend vẫn bán được hàng | Thêm Nginx và Redis phải vận hành; Nginx là điểm chết duy nhất mới |
| Redis chết vẫn phục vụ được | Đăng xuất không có hiệu lực trong lúc đó |
| MySQL chết thì báo lỗi trong vài giây | Đông khách tranh một SKU thì có 503 dù MySQL khỏe |
| Mất MySQL chính vẫn xem được sản phẩm (khi bật replica) | Danh mục có thể cũ tối đa khoảng 750 ms; tốn thêm một MySQL |
| Chép bất đồng bộ nên không làm chậm đặt hàng | Không bảo đảm mất 0 đơn khi MySQL chính chết |
| Biết hỏng ở đâu trong khoảng 15 giây | CPU backend tăng 6,9–7,5 điểm % |
| Có HTTPS mà không mở cổng (Cloudflare Tunnel) | Cloudflare nhìn thấy nội dung đã giải mã |

## 4. Kết quả trước và sau

Bảng đầy đủ ở [results.md, mục 5](../results.md#5-chịu-lỗi-và-phục-hồi). Các kết quả chính:

| Sự cố | Trước | Sau | Trạng thái |
|---|---|---|---|
| Tắt 1 backend khi có tải | Lỗi 34,09%, gián đoạn 26,34 giây (chỉ 1 backend) | Lỗi 0%, không gián đoạn | Đạt |
| Tắt MySQL, đang đọc | Chậm nhất 60,0 giây | Chậm nhất 4,2 giây | Đạt |
| Nâng replica khi MySQL chính chết | Mất 210 đơn (quy trình cũ) | Mất 0/2.751 đơn | Đạt, nhưng không bảo đảm |
| Xem sản phẩm khi MySQL chính chết | Thành công 15,9% | Thành công 100% (bật replica) | Đạt |
| Cảnh báo sự cố | Không có | Trong 9–15 giây | Đạt |
| Chi phí CPU của giám sát | – | +6,9–7,5 điểm %, ngưỡng 5 | Chưa đạt |

Chi phí giám sát trước đó là 12–32 điểm %; ngày 23/12 nhóm giảm số chuỗi dữ liệu mỗi backend từ 457 xuống 126 rồi đo lại.

## 5. Hạn chế

- Một Nginx, một máy. Chuyển database làm tay, và sau khi chuyển không còn replica.
- **Thời gian phục hồi gần đây chưa đạt ngưỡng 30 giây.** Diễn tập 23/12 trên máy 3 GB RAM: backend chạy lại sau 35–45 giây, chuyển database
  mất 75,5 giây. Phần lớn là thời gian khởi động backend: khoảng 43 giây trên máy này, 19–23 giây trên Kaggle.
- Backend mất MySQL vẫn nhận request từ Nginx, vì bản Nginx miễn phí không đọc readiness.
- `GET /api/health` vẫn luôn trả `UP`. Muốn biết tình trạng thật phải dùng `/actuator/health/readiness`.
- Quick Tunnel của Cloudflare mất địa chỉ khi máy ngủ lâu. Có tên miền riêng thì dùng đường hầm cố định.
- Chưa có cách cập nhật bản mới mà không gián đoạn (VĐ-21).

**Nguồn:** [ADR Cloudflare](../../worklogs/2026-12-23_hieunh_infra_adr-cloudflare.md),
[multi-instance và Redis](../../worklogs/2026-12-08_dagoustic_arch_multi-instance-redis-cache.md),
[ADR replica (L9)](../../worklogs/2026-12-15_sonha_db_adr-mysql-replication.md),
[ADR báo lỗi sớm (INFRA-01)](../../worklogs/2026-12-22_sonha_infra_adr-db-fail-fast.md),
[ADR giám sát (OBS-01)](../../worklogs/2026-12-22_sonha_infra_adr-observability.md),
[một cổng và Cloudflare](../../worklogs/2026-12-23_hieunh_infra_single-port-cloudflare.md),
[gọn số đo](../../worklogs/2026-12-23_hieunh_performance_lean-metrics.md),
[diễn tập sự cố](../../worklogs/2026-12-23_hieunh_test_failure-drills.md).
