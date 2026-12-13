# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-13T05:56:00.010895+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `A, B, C, D`

## Suite A: Cân bằng tải & Đồng bộ phân tán
- **TC-A1_load_balancing**: `PASS` — `{"pass": true, "distribution": {"api-1": 18, "api-2": 2}}`
- **TC-A2_cache_sync**: `PASS` — `{"pass": true, "redis_dbsize": 1, "note": "Verified Redis cache population (set BOOTSTRAP_ADMIN_EMAIL/PASSWORD in .env for write-invalidation check)"}`
- **TC-A3_jwt_logout_sync**: `PASS` — `{"pass": true, "before_ok": true, "logout_ok": true, "leaked_tokens": 0}`
- **TC-A4_distributed_rate_limit**: `PASS` — `{"pass": true, "first_20_non_429": true, "last_5_429": true, "retry_after": "60"}`

## Suite B: Hiệu năng đầu cuối & Tài nguyên
| Endpoint | Requests | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/products` | 19505 | 0.0 | 649.65 | 21.0 | 33.61 | 45.02 |
| `GET /api/products/{id}` | 5515 | 0.0 | 183.69 | 19.54 | 30.38 | 40.36 |
| `GET /api/health` | 2720 | 0.0 | 90.59 | 17.85 | 26.92 | 34.74 |
| **Aggregated** | **27740** | **0.0** | **923.93** | **20.4** | **32.5** | **43.68** |

- **Redis:** `hits=24993`, `misses=19532`, **hit_rate=56.13%**, `memory=1.22M`, `evicted=0`
- **MySQL lock delta:** `{"Innodb_row_lock_time": 0, "Innodb_row_lock_waits": 0}`

| Container | CPU% | Memory Usage | Mem% |
| :--- | ---: | ---: | ---: |
| `single-store-team-api-1-1` | 0.61% | 625.1MiB / 7.601GiB | 8.03% |
| `single-store-team-api-2-1` | 0.58% | 480.4MiB / 7.601GiB | 6.17% |
| `single-store-team-nginx-1` | 0.00% | 17.28MiB / 7.601GiB | 0.22% |
| `single-store-team-redis-1` | 0.92% | 13.32MiB / 7.601GiB | 0.17% |
| `single-store-team-mysql-1` | 1.10% | 492.9MiB / 7.601GiB | 6.33% |

## Suite C: High Availability & Failover (Stop `api-1`)
- Kết quả: **`PASS`** — Tổng `4028` reqs, lỗi `0` (`0.0%`), node phục vụ lúc outage: `{'api-1': 40, 'api-2': 110}`, Redis keys: `4 → 4`.

## Suite D: Redis Graceful Fallback
- Kết quả: **`PASS`** — Khi tắt Redis: `/api/health`=`200`, `/api/products`=`200`; sau khi bật lại Redis keys=`2`.
