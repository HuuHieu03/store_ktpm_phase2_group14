# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-23T09:04:58.352086+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `C`

## Suite C: Đối chứng A/B Failover & Recovery — `PASS`
| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |
| :--- | :---: | :---: |
| **Tổng requests / Lỗi (%)** | 3472 / **659 (18.98%)** | 9612 / **0 (0.0%)** |
| **Service Downtime (s)** | **59.95s** | **0.0s** |
| **`api-1` Recovery Time (s)** | 30.83s | 34.87s |
| **Pha 1 Normal (`p50 / p95 / max`)** | 34.04 / 2882.34 / 4014.92 ms | 18.35 / 122.28 / 624.56 ms |
| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | 2836.72 / 4011.8 / 4037.09 ms (100.0%) | 17.81 / 2839.62 / 2870.46 ms (0.0%) |
| **Pha 3 Recovery (`p50 / p95 / max`)** | 18.56 / 219.15 / 3151.13 ms | 32.89 / 169.37 / 1986.2 ms |
| **Redis keys (trước → sau kill)** | 4 → 4 | 4 → 4 |
