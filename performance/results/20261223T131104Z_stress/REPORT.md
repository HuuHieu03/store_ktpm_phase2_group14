# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `stress`
- Thời điểm UTC: 2026-12-23T13:13:40.448294+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Trọng số tác vụ mục tiêu: 60% danh sách sản phẩm, 15% chi tiết, 10% đăng nhập, 10% đơn của tôi, 5% tạo đơn.
- Mỗi người dùng ảo có một sản phẩm tồn kho lớn riêng; request chuẩn bị tài khoản/sản phẩm không tính vào số liệu Locust.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| smoke | 5 | 60 | 150 | 0 | 0.0 | 2.54 | 8.0 | 160.0 | 170.0 |
| baseline | 10 | 60 | 289 | 0 | 0.0 | 4.9 | 5.0 | 140.0 | 170.0 |
| main | 30 | 90 | 1316 | 0 | 0.0 | 14.76 | 4.0 | 140.0 | 150.0 |
| high | 60 | 90 | 2537 | 0 | 0.0 | 28.44 | 4.0 | 140.0 | 170.0 |
| stress_100 | 100 | 90 | 4245 | 0 | 0.0 | 47.55 | 4.0 | 140.0 | 170.0 |
| stress_150 | 150 | 90 | 6332 | 0 | 0.0 | 70.88 | 4.0 | 150.0 | 200.0 |
| stress_200 | 200 | 90 | 8525 | 0 | 0.0 | 95.39 | 4.0 | 150.0 | 210.0 |
| stress_250 | 250 | 90 | 10590 | 0 | 0.0 | 118.19 | 5.0 | 180.0 | 370.0 |
| stress_300 | 300 | 90 | 12754 | 0 | 0.0 | 142.27 | 5.0 | 200.0 | 370.0 |
| stress_400 | 400 | 90 | 15991 | 63 | 0.39 | 177.98 | 9.0 | 1400.0 | 2100.0 |
| stress_500 | 500 | 90 | 19463 | 406 | 2.09 | 216.66 | 10.0 | 2000.0 | 2200.0 |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| smoke | 0 | 0 | 0 | 0 |
| baseline | 0 | 0 | 0 | 0 |
| main | 0 | 0 | 0 | 0 |
| high | 0 | 0 | 0 | 0 |
| stress_100 | 0 | 0 | 0 | 0 |
| stress_150 | 0 | 0 | 0 | 0 |
| stress_200 | 0 | 0 | 0 | 0 |
| stress_250 | 0 | 0 | 0 | 0 |
| stress_300 | 0 | 0 | 0 | 0 |
| stress_400 | 0 | 0 | 0 | 0 |
| stress_500 | 0 | 0 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 82192; tổng request thất bại: 469.
- RPS từ pha đầu đến pha cuối có số liệu: 2.54 → 216.66; p95 trong khoảng 140.0–2000.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
