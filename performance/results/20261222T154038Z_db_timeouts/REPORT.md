# Giới hạn thời gian chờ MySQL (INFRA-01)

- Thời điểm UTC: 2026-12-22T15:40:38+00:00
- Git commit: `34a880d3e9215808872b527dd496efa92febe9c9`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)
- Lệnh: `python3 scripts/verify_db_timeouts.py`

| Bước | Tiêu chí | Kết quả |
|---|---|---|
| `kill` | AC-1, AC-2 | Đạt |
| `kill_old` | so sánh | Chỉ để so |
| `pause` | AC-3, AC-5 | Đạt |
| `replay` | AC-3, AC-4 | Đạt |
| `lock` | AC-8 | Đạt |
| `migration` | AC-10 | Đạt |

## Thời gian phản hồi

| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |
|---|---|---:|---:|---:|---:|---|
| `kill` | read | 2400 | 3.011 | 3.025 | 4.181 | 500 DATABASE_ERROR: 2400 |
| `kill` | order | 60 | 3.011 | 3.034 | 3.653 | 503 SERVICE_BUSY: 60 |
| `kill` | health | 60 | 0.005 | 0.019 | 0.021 | 200: 60 |
| `kill_old` | read | 2400 | 30.001 | 30.005 | 60.011 | 502: 2344, 504: 56 |
| `kill_old` | order | 60 | 30.002 | 30.009 | 30.01 | 502: 27, 504: 33 |
| `kill_old` | health | 60 | 0.008 | 30.007 | 30.01 | 200: 20, 502: 40 |
| `pause` | read | 900 | 3.009 | 3.016 | 10.018 | 200: 61, 500 DATABASE_ERROR: 839 |
| `pause` | order | 900 | 3.008 | 3.013 | 3.025 | 201: 61, 503 SERVICE_BUSY: 839 |
| `pause` | health | 45 | 0.003 | 0.007 | 0.008 | 200: 45 |
| `replay` | order bị treo | 175 | 3.018 | 15.044 | 15.218 | 500 DATABASE_ERROR: 18, 503 SERVICE_BUSY: 157 |
| `lock` | order chờ khoá | 1 | 5.047 | 5.047 | 5.047 | 503 SERVICE_BUSY: 1 |

## Số đo khác

- `kill` phục vụ lại sau khi MySQL chạy (s): {'api-1': 5.9, 'api-2': 5.4}
- `kill_old` phục vụ lại sau khi MySQL chạy (s): {'api-1': 12.3, 'api-2': 5.2}
- `pause` phục vụ lại sau khi MySQL hết treo (s): {'api-1': 0.1, 'api-2': 0.3}
- `replay` số lần treo: 20
- `replay` số key: 320
- `replay` số đơn trong DB: 320
- `replay` đơn đã lưu mà client nhận lỗi: 4
- `migration` migration chạy (ms): 20006
