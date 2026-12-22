# Kiểm chứng giám sát (OBS-01)

- Thời điểm UTC: 2026-12-21T15:24:59.044598+00:00
- Git commit: `e9ef9119e84fcc49a0e902ff0df4e7ef0b032f6e`
- Nơi chạy: Docker local, Nginx + 2 BE + MySQL + Redis + Prometheus
- Lệnh: `python3 scripts/verify_observability.py`
- Kết quả: **6/8 bước đạt**

| Bước | Kết quả | Đo được |
|---|---|---|
| `healthy` | Đạt | Liveness/readiness api-1 200/200; api-2 200/200; Prometheus thấy api-1:8081 up, api-2:8081 up |
| `exposure` | Đạt | Qua Nginx: `/actuator/prometheus` 404, `/actuator/health` 404, `/actuator/health/readiness` 404; dữ liệu cá nhân tìm thấy: log 0, số đo 0 |
| `request_id` | Đạt | 7 response (200, 400, 401, 403, 404, 409, 429), sai lệch 0 |
| `trace` | Đạt | Lần được 20/20 request lỗi; đã gửi 401: 4923, 200: 36638, 404: 7301 |
| `fault_mysql` | Đạt | Readiness 503 sau (s): api-1 5,1; api-2 5,9; liveness: api-1 200; api-2 200; trả lời lâu nhất 0,0012 s; sẵn sàng lại sau khi MySQL lên (s): api-1 0,2; api-2 6,3 |
| `fault_redis` | Đạt | Readiness khi Redis tắt: api-1 200; api-2 200; số lần dự phòng: rate_limit: 1, product_cache: 20, token_revocation: 20 |
| `alerts` | **Không đạt** | 4/5 ca đạt, xem bảng dưới |
| `idle_queries` | **Không đạt** | 71,8 truy vấn/phút, đo 300 s; mong đợi: 2 backends x 12 probes/min = 24 SELECT 1 |

## Cảnh báo

Ca C-3 tính từ lỗi 5xx đầu tiên, các ca khác tính từ lúc gây lỗi.

| Ca | Cảnh báo | Bật sau s | Tắt sau khi phục hồi s | Kết quả |
|---|---|---:|---:|---|
| C-1 pause api-2 | BackendDown | 15 | 4,1 | Đạt |
| C-1 stop api-2 | BackendDown | 15,2 | 3,1 | Đạt |
| C-2 stop mysql | BackendNotReady | 15,4 | 12,2 | Đạt |
| C-3 5xx while mysql is down | High5xxRate | 35 | 12,2 | **Không đạt** |
| C-4 stop redis | TokenRevocationFallback | 4 | 60,1 | Đạt |

Request gửi trong lúc thử cảnh báo (0 = không có phản hồi): 200: 252256, 0: 90, 500: 20.

## Tệp minh chứng

`summary.json` gốc nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261221T152459Z_obs/`.
