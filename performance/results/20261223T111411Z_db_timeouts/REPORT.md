# Giới hạn thời gian chờ MySQL (INFRA-01)

- Thời điểm UTC: 2026-12-23T11:14:11+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef + thay đổi chưa commit`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)
- Lệnh: `python3 scripts/verify_db_timeouts.py`

| Bước | Tiêu chí | Kết quả |
|---|---|---|
| `lock` | AC-8 | Đạt |

## Thời gian phản hồi

| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |
|---|---|---:|---:|---:|---:|---|
| `lock` | order chờ khoá | 1 | 4.922 | 4.922 | 4.922 | 503 SERVICE_BUSY: 1 |

## Số đo khác

