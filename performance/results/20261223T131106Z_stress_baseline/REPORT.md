# Báo cáo kiểm thử tải Single Store Team

- Thời điểm UTC: 2026-12-23T13:13:11.134490+00:00
- Git commit: `98a9ba90726133646e82f0166f998017121e602f`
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
| smoke | 5 | 60 | 147 | 0 | 0.0 | 2.5 | 10.0 | 110.0 | 140.0 |
| baseline | 10 | 60 | 294 | 0 | 0.0 | 5.01 | 8.0 | 110.0 | 110.0 |
| main | 30 | 90 | 1298 | 0 | 0.0 | 14.56 | 6.0 | 99.0 | 110.0 |
| high | 60 | 90 | 2541 | 0 | 0.0 | 28.49 | 6.0 | 100.0 | 120.0 |
| stress_100 | 100 | 90 | 4284 | 0 | 0.0 | 48.03 | 5.0 | 100.0 | 120.0 |
| stress_150 | 150 | 90 | 6393 | 0 | 0.0 | 71.63 | 5.0 | 110.0 | 130.0 |
| stress_200 | 200 | 90 | 8457 | 0 | 0.0 | 94.71 | 5.0 | 110.0 | 150.0 |
| stress_250 | 250 | 90 | 10599 | 0 | 0.0 | 118.5 | 6.0 | 120.0 | 180.0 |
| stress_300 | 300 | 90 | 12668 | 0 | 0.0 | 141.21 | 10.0 | 150.0 | 290.0 |
| stress_400 | 400 | 90 | 16396 | 0 | 0.0 | 183.79 | 38.0 | 310.0 | 550.0 |
| stress_500 | 500 | 90 | 18266 | 0 | 0.0 | 204.19 | 210.0 | 790.0 | 1100.0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 81343; tổng request thất bại: 0.
- RPS từ pha đầu đến pha cuối có số liệu: 2.5 → 204.19; p95 trong khoảng 99.0–790.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả là baseline Pha 1, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
