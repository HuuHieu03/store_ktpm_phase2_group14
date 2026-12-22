# Kiểm chứng giám sát (OBS-01)

- Thời điểm UTC: 2026-12-22T07:36:48.858012+00:00
- Git commit: `a2ae71c4861daf1d00d259dc59d9ffed3eee01e0`
- Nơi chạy: Docker local, Nginx + 2 BE + MySQL + Redis + Prometheus
- Lệnh: `python3 scripts/verify_observability.py`
- Kết quả: **8/8 bước đạt**

| Bước | Kết quả | Đo được |
|---|---|---|
| `healthy` | Đạt | Liveness/readiness api-1 200/200; api-2 200/200; Prometheus thấy api-1:8081 up, api-2:8081 up |
| `exposure` | Đạt | Qua Nginx: `/actuator/prometheus` 404, `/actuator/health` 404, `/actuator/health/readiness` 404; dữ liệu cá nhân tìm thấy: log 0, số đo 0 |
| `request_id` | Đạt | 7 response (200, 400, 401, 403, 404, 409, 429), sai lệch 0 |
| `trace` | Đạt | Lần được 20/20 request lỗi; đã gửi 401: 2155, 404: 3312, 200: 16371 |
| `fault_mysql` | Đạt | Readiness 503 sau (s): api-1 3,8; api-2 4,4; liveness: api-1 200; api-2 200; trả lời lâu nhất 0,0028 s; sẵn sàng lại sau khi MySQL lên (s): api-1 2,8; api-2 0,1 |
| `fault_redis` | Đạt | Readiness khi Redis tắt: api-1 200; api-2 200; số lần dự phòng: rate_limit: 1, product_cache: 20, token_revocation: 20 |
| `alerts` | Đạt | 5/5 ca đạt, xem bảng dưới |
| `idle_queries` | Đạt | 2 BE: 24 truy vấn/phút + 37 ping/phút; mọi client: 73,4/phút; đo 300 s |

## Cảnh báo

Ca C-3 tính từ lỗi 5xx đầu tiên, các ca khác tính từ lúc gây lỗi.

| Ca | Cảnh báo | Bật sau s | Tắt sau khi phục hồi s | Kết quả |
|---|---|---:|---:|---|
| C-1 pause api-2 | BackendDown | 15 | 5,2 | Đạt |
| C-1 stop api-2 | BackendDown | 14,3 | 3,1 | Đạt |
| C-2 stop mysql | BackendNotReady | 9,4 | 23,9 | Đạt |
| C-3 500 from a read-only MySQL | High5xxRate | 9,7 | 59,4 | Đạt |
| C-4 stop redis | TokenRevocationFallback | 9,2 | 63,4 | Đạt |

Quan sát thêm khi dừng hẳn MySQL: lỗi 5xx đầu tiên sau 0,3 s, `High5xxRate` bật sau 59,5 s. Request treo tới `connectionTimeout` 30 s của Hikari thay vì thất bại nhanh (Q12).

Request gửi trong lúc thử cảnh báo (0 = không có phản hồi): 200: 318011, 0: 150, 500: 10.

## Tệp minh chứng

`summary.json` gốc nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261222T073648Z_obs/`.
