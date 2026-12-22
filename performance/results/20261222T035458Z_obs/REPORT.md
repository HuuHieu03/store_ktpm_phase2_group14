# Kiểm chứng giám sát (OBS-01)

- Thời điểm UTC: 2026-12-22T03:54:58.484070+00:00
- Git commit: `e9ef9119e84fcc49a0e902ff0df4e7ef0b032f6e`
- Nơi chạy: Docker local, Nginx + 2 BE + MySQL + Redis + Prometheus
- Lệnh: `python3 scripts/verify_observability.py`
- Kết quả: **6/7 bước đạt**; không có số liệu bước `idle_queries`

| Bước | Kết quả | Đo được |
|---|---|---|
| `healthy` | Đạt | Liveness/readiness api-1 200/200; api-2 200/200; Prometheus thấy api-1:8081 up, api-2:8081 up |
| `exposure` | Đạt | Qua Nginx: `/actuator/prometheus` 404, `/actuator/health` 404, `/actuator/health/readiness` 404; dữ liệu cá nhân tìm thấy: log 0, số đo 0 |
| `request_id` | Đạt | 7 response (200, 400, 401, 403, 404, 409, 429), sai lệch 0 |
| `trace` | Đạt | Lần được 20/20 request lỗi; đã gửi 401: 2186, 404: 3336, 200: 16578 |
| `fault_mysql` | Đạt | Readiness 503 sau (s): api-1 3,6; api-2 3,5; liveness: api-1 200; api-2 200; trả lời lâu nhất 0,0017 s; sẵn sàng lại sau khi MySQL lên (s): api-1 2,2; api-2 0,1 |
| `fault_redis` | Đạt | Readiness khi Redis tắt: api-1 200; api-2 200; số lần dự phòng: rate_limit: 1, product_cache: 20, token_revocation: 20 |
| `alerts` | **Không đạt** | 4/5 ca đạt, xem bảng dưới |

## Cảnh báo

Ca C-3 tính từ lỗi 5xx đầu tiên, các ca khác tính từ lúc gây lỗi.

| Ca | Cảnh báo | Bật sau s | Tắt sau khi phục hồi s | Kết quả |
|---|---|---:|---:|---|
| C-1 pause api-2 | BackendDown | 18,1 | 5,1 | Đạt |
| C-1 stop api-2 | BackendDown | 14,3 | 4,1 | Đạt |
| C-2 stop mysql | BackendNotReady | 14,7 | 22,6 | Đạt |
| C-3 5xx while mysql is down | High5xxRate | 59,7 | 22,6 | **Không đạt** |
| C-4 stop redis | TokenRevocationFallback | 8 | 58,6 | Đạt |

Request gửi trong lúc thử cảnh báo (0 = không có phản hồi): 200: 207591, 0: 150, 500: 10.

## Tệp minh chứng

`summary.json` gốc nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261222T035458Z_obs/`.
