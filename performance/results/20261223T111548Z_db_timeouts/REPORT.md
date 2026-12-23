# Giới hạn thời gian chờ MySQL (INFRA-01)

- Thời điểm UTC: 2026-12-23T11:15:48+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef + thay đổi chưa commit`
- Nơi chạy: Docker local, stack tạm riêng (Nginx + 2 BE + MySQL + Redis)
- Lệnh: `python3 scripts/verify_db_timeouts.py`

| Bước | Tiêu chí | Kết quả |
|---|---|---|
| `replay` | AC-3, AC-4 | Đạt |

## Thời gian phản hồi

| Bước | Loại request | Số lượng | p50 (s) | p95 (s) | Lâu nhất (s) | Phản hồi |
|---|---|---:|---:|---:|---:|---|
| `replay` | order bị treo | 154 | 2.875 | 14.329 | 15.812 | 500 DATABASE_ERROR: 28, 503 SERVICE_BUSY: 126 |

## Số đo khác

- `replay` số lần treo: 20
- `replay` số key: 320
- `replay` số đơn trong DB: 320
- `replay` đơn đã lưu mà client nhận lỗi: 6
