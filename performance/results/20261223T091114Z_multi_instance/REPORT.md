# Báo cáo Kiểm thử Kiến trúc Multi-Instance (Nginx + 2 BE + Redis)

- Thời điểm UTC: `2026-12-23T09:11:14.225549+00:00`
- Base URL: `http://127.0.0.1:18081`
- Suites đã chạy: `C`

## Suite C: Đối chứng A/B Failover & Recovery — `PASS`
| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |
| :--- | :---: | :---: |
| **Tổng requests / Lỗi (%)** | 17920 / **10759 (60.04%)** | 15146 / **0 (0.0%)** |
| **Service Downtime (s)** | **68.78s** | **0.0s** |
| **`api-1` Recovery Time (s)** | 40.92s | 44.93s |
| **Pha 1 Normal (`p50 / p95 / max`)** | 13.66 / 99.98 / 1054.46 ms | 24.21 / 108.02 / 1546.13 ms |
| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | 7.09 / 43.13 / 971.33 ms (94.41%) | 13.54 / 108.64 / 952.43 ms (0.0%) |
| **Pha 3 Recovery (`p50 / p95 / max`)** | 15.15 / 128.27 / 1353.95 ms | 24.13 / 134.44 / 1221.89 ms |
| **Redis keys (trước → sau kill)** | 3 → 2 | 3 → 3 |
