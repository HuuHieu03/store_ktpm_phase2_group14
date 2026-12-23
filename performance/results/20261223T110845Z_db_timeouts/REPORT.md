# Giới hạn thời gian chờ MySQL (INFRA-01)

- Thời điểm UTC: 2026-12-23T11:08:45+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef + thay đổi chưa commit`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)
- Lệnh: `python3 scripts/verify_db_timeouts.py`

| Bước | Tiêu chí | Kết quả |
|---|---|---|
| `kill` | AC-1, AC-2 | Đạt |

## Thời gian phản hồi

| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |
|---|---|---:|---:|---:|---:|---|
| `kill` | read | 2400 | 2.86 | 2.891 | 3.031 | 500 DATABASE_ERROR: 2400 |
| `kill` | order | 60 | 2.859 | 2.922 | 3.031 | 503 SERVICE_BUSY: 60 |
| `kill` | health | 60 | 0.015 | 0.031 | 0.063 | 200: 60 |

## Số đo khác

- `kill` phục vụ lại sau khi MySQL chạy (s): {'api-1': 8.3, 'api-2': 8.8}
