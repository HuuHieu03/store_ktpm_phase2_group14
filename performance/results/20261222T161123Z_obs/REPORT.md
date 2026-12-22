# Kiểm chứng giám sát sau INFRA-01 (OBS-01)

- Thời điểm UTC: 2026-12-22T16:11:23.163284+00:00
- Git commit: `951a3488f214c06bbce67ac21da7a4b354e80e18`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis + Prometheus)
- Lệnh: `python3 scripts/verify_observability.py --all`
- Kết quả: **8/8 bước đạt**

| Bước | Kết quả | Đo được |
|---|---|---|
| `healthy` | Đạt | Liveness/readiness cả 2 BE 200/200; Prometheus thấy cả 2 BE |
| `exposure` | Đạt | 3 đường dẫn `/actuator` qua Nginx đều 404; dữ liệu cá nhân trong log và số đo: 0 |
| `request_id` | Đạt | 7 response, sai lệch 0 |
| `trace` | Đạt | Lần được 20/20 request lỗi |
| `fault_mysql` | Đạt | Readiness 503 sau (s): api-1 5,6; api-2 4,8; sẵn sàng lại (s): api-1 6,1; api-2 0,1 |
| `fault_redis` | Đạt | Readiness cả 2 BE vẫn 200 khi Redis tắt; dự phòng: rate_limit: 1, product_cache: 20, token_revocation: 20 |
| `alerts` | Đạt | 5/5 ca đạt |
| `idle_queries` | Đạt | 2 BE: 24,0 truy vấn/phút + 36,2 ping/phút |

## Cảnh báo

Ca C-3 tính từ lỗi 5xx đầu tiên, các ca khác tính từ lúc gây lỗi.

| Ca | Cảnh báo | Bật sau s | Tắt sau khi phục hồi s |
|---|---|---:|---:|
| C-1 pause api-2 | BackendDown | 22,1 | 5,3 |
| C-1 stop api-2 | BackendDown | 13,4 | 0,1 |
| C-2 stop mysql | BackendNotReady | 13,5 | 32,7 |
| C-3 500 from a read-only MySQL | High5xxRate | 4,8 | 54,2 |
| C-4 stop redis | TokenRevocationFallback | 4,1 | 63,2 |

Khi dừng hẳn MySQL: lỗi 5xx đầu tiên sau 0,5 s, `High5xxRate` bật sau **13,5 s**. Trước INFRA-01 là 59,5 s ([lượt trước](../20261222T073648Z_obs/REPORT.md)), vì request treo tới 30 s thay vì báo lỗi.

Request gửi trong lúc thử cảnh báo (0 = không có phản hồi): 200: 353587, 0: 30, 500: 675.
