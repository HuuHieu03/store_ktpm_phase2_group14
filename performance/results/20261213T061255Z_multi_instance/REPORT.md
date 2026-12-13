# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-13T06:12:55.988669+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `A, B, C, D`

## Suite A: Cân bằng tải & Đồng bộ phân tán
- **TC-A1_load_balancing**: `PASS` — `{"pass": true, "distribution": {"api-2": 11, "api-1": 9}}`
- **TC-A2_cache_sync**: `PASS` — `{"pass": true, "redis_dbsize": 2, "note": "Verified Redis cache population (set BOOTSTRAP_ADMIN_EMAIL/PASSWORD in .env for write-invalidation check)"}`
- **TC-A3_jwt_logout_sync**: `PASS` — `{"pass": true, "before_ok": true, "logout_ok": true, "leaked_tokens": 0}`
- **TC-A4_distributed_rate_limit**: `PASS` — `{"pass": true, "first_20_non_429": true, "last_5_429": true, "retry_after": "60"}`

## Suite B: Hiệu năng đầu cuối & Tài nguyên
| Endpoint | Requests | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/products` | 18170 | 0.0 | 604.38 | 22.17 | 39.68 | 53.2 |
| `GET /api/products/{id}` | 5059 | 0.0 | 168.28 | 20.63 | 35.44 | 46.98 |
| `GET /api/health` | 2517 | 0.0 | 83.72 | 18.15 | 30.51 | 42.3 |
| **Aggregated** | **25746** | **0.0** | **856.38** | **21.43** | **38.39** | **51.7** |

- **Redis:** `hits=41364`, `misses=35`, **hit_rate=99.92%**, `memory=1.25M`, `evicted=0`
- **MySQL lock delta:** `{"Innodb_row_lock_time": 0, "Innodb_row_lock_waits": 0}`

| Container | CPU% | Memory Usage | Mem% |
| :--- | ---: | ---: | ---: |
| `single-store-team-api-1-1` | 0.58% | 481.3MiB / 7.601GiB | 6.18% |
| `single-store-team-api-2-1` | 0.50% | 664.1MiB / 7.601GiB | 8.53% |
| `single-store-team-nginx-1` | 0.00% | 17.74MiB / 7.601GiB | 0.23% |
| `single-store-team-redis-1` | 9.74% | 11.33MiB / 7.601GiB | 0.15% |
| `single-store-team-mysql-1` | 1.20% | 510.9MiB / 7.601GiB | 6.56% |

## Suite C: High Availability & Failover (Stop `api-1`)
- Kết quả: **`PASS`** — Tổng `3938` reqs, lỗi `0` (`0.0%`), node phục vụ lúc outage: `{'api-2': 129, 'api-1': 55}`, Redis keys: `5 → 5`.

## Suite D: Redis Graceful Fallback
- Kết quả: **`PASS`** — Khi tắt Redis: `/api/health`=`200`, `/api/products`=`200`; sau khi bật lại Redis keys=`3`.
