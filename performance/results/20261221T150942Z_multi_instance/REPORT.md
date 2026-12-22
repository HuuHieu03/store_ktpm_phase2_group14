# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-21T15:09:42.976570+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `A`

## Suite A: Cân bằng tải & Đồng bộ phân tán
- **TC-A1_load_balancing**: `PASS` — `{"pass": true, "distribution": {"api-1": 12, "api-2": 8}}`
- **TC-A2_cache_sync**: `PASS` — `{"pass": true, "redis_dbsize": 3, "note": "Verified Redis cache population (set BOOTSTRAP_ADMIN_EMAIL/PASSWORD in .env for write-invalidation check)"}`
- **TC-A3_jwt_logout_sync**: `PASS` — `{"pass": true, "before_ok": true, "logout_ok": true, "leaked_tokens": 0}`
- **TC-A4_distributed_rate_limit**: `PASS` — `{"pass": true, "first_20_non_429": true, "last_5_429": true, "retry_after": "60"}`

## Tệp minh chứng

`summary.json` gốc nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261221T150942Z_multi_instance/`.
