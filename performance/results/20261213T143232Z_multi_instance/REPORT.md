# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-13T14:32:32.929875+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `C, D, E`

## Suite C: Đối chứng A/B Failover & Recovery — `PASS`
| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |
| :--- | :---: | :---: |
| **Tổng requests / Lỗi (%)** | 308 / **105 (34.09%)** | 8576 / **0 (0.0%)** |
| **Service Downtime (s)** | **26.34s** | **0.0s** |
| **`api-1` Recovery Time (s)** | 12.17s | 12.54s |
| **Pha 1 Normal (`p50 / p95 / max`)** | 43.09 / 4011.4 / 4038.92 ms | 16.63 / 39.11 / 80.53 ms |
| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | 3017.51 / 4031.44 / 4038.4 ms (100.0%) | 18.37 / 3018.97 / 3045.99 ms (0.0%) |
| **Pha 3 Recovery (`p50 / p95 / max`)** | 3003.88 / 3034.95 / 3045.14 ms | 12.35 / 32.37 / 769.93 ms |
| **Redis keys (trước → sau kill)** | 2 → 2 | 2 → 2 |

## Suite D: Redis Graceful Fallback & Latency — `PASS`
- Baseline `/api/products` (Redis UP, 30 reqs): `p50=15.29ms`, `p95=31.22ms`, `max=33.49ms`
- Khi Redis DOWN: `/api/health=200`, `/api/products` (`{200: 30}`): `p50=524.12ms`, `p95=557.87ms`, `max=562.15ms`; `/api/auth/login` (`{401: 5}`)
- Sau khi bật lại Redis: `keys=1`

## Suite E: Kịch bản sự cố bổ sung
- **TC-E1_mysql_outage**: `FAIL` — `{"pass": false, "outage_status": 0, "outage_code": "", "leaked_internal_details": false, "recovery_s": 6.85, "post_recovery_login_status": 401}`
- **TC-E2_restart_all_be_cache_survives**: `FAIL` — `{"pass": false, "redis_dbsize_before": 4, "redis_dbsize_after": 3}`
