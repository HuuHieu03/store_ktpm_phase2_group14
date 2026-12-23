# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-23T08:53:41.009616+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `A, B, C, D, E`

## Suite A: Cân bằng tải & Đồng bộ phân tán
- **TC-A1_load_balancing**: `PASS` — `{"pass": true, "distribution": {"api-2": 10, "api-1": 10}}`
- **TC-A2_cache_sync**: `PASS` — `{"pass": true, "stale_reads": 0, "redis_dbsize": 2}`
- **TC-A3_jwt_logout_sync**: `PASS` — `{"pass": true, "before_ok": true, "logout_ok": true, "leaked_tokens": 0}`
- **TC-A4_distributed_rate_limit**: `PASS` — `{"pass": true, "first_20_non_429": true, "last_5_429": true, "retry_after": "60"}`

## Suite B: Hiệu năng đầu cuối & Tài nguyên
| Endpoint | Requests | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `GET /api/products` | 4805 | 0.0 | 159.47 | 74.3 | 198.82 | 324.13 |
| `GET /api/products/{id}` | 1304 | 0.0 | 43.28 | 64.22 | 188.64 | 296.25 |
| `GET /api/health` | 653 | 0.0 | 21.67 | 70.36 | 191.61 | 295.37 |
| **Aggregated** | **6762** | **0.0** | **224.42** | **71.16** | **195.34** | **318.71** |

- **Redis:** `hits=10895`, `misses=19`, **hit_rate=99.83%**, `memory=1.23M`, `evicted=0`
- **MySQL lock delta:** `{"Innodb_row_lock_time": 0, "Innodb_row_lock_waits": 0}`

| Container | CPU% | Memory Usage | Mem% |
| :--- | ---: | ---: | ---: |
| `single-store-team-drill-grafana-1` | 0.63% | 92.74MiB / 2.838GiB | 3.19% |
| `single-store-team-drill-prometheus-1` | 0.00% | 38.39MiB / 2.838GiB | 1.32% |
| `single-store-team-drill-nginx-1` | 0.00% | 10.22MiB / 128MiB | 7.99% |
| `single-store-team-drill-api-2-1` | 0.26% | 505.5MiB / 1GiB | 49.36% |
| `single-store-team-drill-api-1-1` | 0.27% | 491MiB / 1GiB | 47.95% |
| `single-store-team-drill-redis-1` | 0.74% | 12.18MiB / 384MiB | 3.17% |
| `single-store-team-drill-mysql-1` | 0.82% | 443.9MiB / 1.5GiB | 28.90% |

## Suite C: Đối chứng A/B Failover & Recovery — `FAIL`
| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |
| :--- | :---: | :---: |
| **Tổng requests / Lỗi (%)** | 284 / **196 (69.01%)** | 4714 / **2 (0.04%)** |
| **Service Downtime (s)** | **2.87s** | **2.82s** |
| **`api-1` Recovery Time (s)** | Nones | Nones |
| **Pha 1 Normal (`p50 / p95 / max`)** | 2832.1 / 2887.68 / 4010.59 ms | 23.19 / 128.54 / 855.36 ms |
| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | 2834.31 / 4023.87 / 4034.06 ms (87.88%) | 11.74 / 2842.59 / 2921.31 ms (0.0%) |
| **Pha 3 Recovery (`p50 / p95 / max`)** | 2840.13 / 3016.04 / 4006.6 ms | 30.93 / 195.59 / 1331.76 ms |
| **Redis keys (trước → sau kill)** | 6 → 3 | 4 → 3 |

## Suite D: Redis Graceful Fallback & Latency — `PASS`
- Baseline `/api/products` (Redis UP, 30 reqs): `p50=10.68ms`, `p95=33.68ms`, `max=34.73ms`
- Khi Redis DOWN: `/api/health=200`, `/api/products` (`{200: 30}`): `p50=19.04ms`, `p95=532.45ms`, `max=5207.2ms`; `/api/auth/login` (`{401: 5}`)
- Sau khi bật lại Redis: `keys=3`

## Suite E: Kịch bản sự cố bổ sung
- **TC-E1_mysql_outage**: `PASS` — `{"pass": true, "outage_status": 500, "outage_code": "DATABASE_ERROR", "leaked_internal_details": false, "recovery_s": 7.34, "post_recovery_login_status": 401}`
- **TC-E2_restart_all_be_cache_survives**: `FAIL` — `{"pass": false, "redis_dbsize_before": 5, "redis_dbsize_after": 4}`
