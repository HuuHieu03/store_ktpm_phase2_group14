# Giới hạn thời gian chờ MySQL (INFRA-01)

- Thời điểm UTC: 2026-12-23T11:11:39+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef + thay đổi chưa commit`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)
- Lệnh: `python3 scripts/verify_db_timeouts.py`

| Bước | Tiêu chí | Kết quả |
|---|---|---|
| `pause` | AC-3, AC-5 | Đạt |

## Thời gian phản hồi

| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |
|---|---|---:|---:|---:|---:|---|
| `pause` | read | 900 | 2.86 | 2.891 | 2.953 | 200: 49, 500 DATABASE_ERROR: 851 |
| `pause` | order | 900 | 2.86 | 2.891 | 15.047 | 201: 32, 500 DATABASE_ERROR: 20, 503 SERVICE_BUSY: 848 |
| `pause` | health | 45 | 0.016 | 0.031 | 0.062 | 200: 45 |

## Số đo khác

- `pause` phục vụ lại sau khi MySQL hết treo (s): {'api-1': 1.4, 'api-2': 1.9}
