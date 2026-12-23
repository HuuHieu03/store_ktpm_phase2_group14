# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `obs`
- Thời điểm UTC: 2026-12-23T14:02:44.158983+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| obs_off_1 | 200 | 90 | 8551 | 0 | 0.0 | 95.68 | 4.0 | 120.0 | 180.0 |
| obs_on_1 | 200 | 90 | 8495 | 0 | 0.0 | 95.02 | 4.0 | 120.0 | 190.0 |
| obs_off_2 | 200 | 90 | 8533 | 0 | 0.0 | 95.38 | 4.0 | 120.0 | 190.0 |
| obs_on_2 | 200 | 90 | 8478 | 0 | 0.0 | 94.84 | 4.0 | 120.0 | 190.0 |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| obs_off_1 | 0 | 0 | 0 | 0 |
| obs_on_1 | 0 | 0 | 0 | 0 |
| obs_off_2 | 0 | 0 | 0 | 0 |
| obs_on_2 | 0 | 0 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 34057; tổng request thất bại: 0.
- RPS từ pha đầu đến pha cuối có số liệu: 95.68 → 94.84; p95 trong khoảng 120.0–120.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
