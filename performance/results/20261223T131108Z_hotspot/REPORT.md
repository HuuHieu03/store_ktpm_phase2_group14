# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `hotspot`
- Thời điểm UTC: 2026-12-23T13:13:32.062029+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản hotspot: mọi người dùng ảo cùng đặt 1 SKU (quantity 1), không think time.
- Mỗi pha dùng một SKU nóng mới; pha `oversell_*` có tồn kho nhỏ nên lỗi `out_of_stock` là kỳ vọng, không phải lỗi hệ thống.
- Locust trả exit code 1 khi có request thất bại; đọc `*_failures.csv` để phân loại.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hotspot_10 | 10 | 60 | 1707 | 0 | 0.0 | 28.89 | 330.0 | 430.0 | 510.0 |
| hotspot_50 | 50 | 60 | 1922 | 0 | 0.0 | 32.51 | 1500.0 | 1700.0 | 1800.0 |
| hotspot_100 | 100 | 90 | 3145 | 0 | 0.0 | 35.26 | 2800.0 | 3100.0 | 3200.0 |
| hotspot_200 | 200 | 90 | 5393 | 2309 | 42.81 | 60.46 | 3200.0 | 3300.0 | 3400.0 |
| oversell_100 | 100 | 60 | 15777 | 15477 | 98.1 | 263.79 | 300.0 | 600.0 | 1600.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| hotspot_10 | 1000000 | 1738 | 1738 | 1707 | 998262 | 998262 | OK |
| hotspot_50 | 1000000 | 1993 | 1993 | 1922 | 998007 | 998007 | OK |
| hotspot_100 | 1000000 | 3262 | 3262 | 3145 | 996738 | 996738 | OK |
| hotspot_200 | 1000000 | 3217 | 3217 | 3084 | 996783 | 996783 | OK |
| oversell_100 | 300 | 300 | 300 | 300 | 0 | 0 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| hotspot_10 | 1737 | 503915 | 0 | 0 |
| hotspot_50 | 1992 | 530746 | 0 | 0 |
| hotspot_100 | 3261 | 811789 | 0 | 0 |
| hotspot_200 | 3216 | 819113 | 0 | 0 |
| oversell_100 | 308 | 91556 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 27944; tổng request thất bại: 17786.
- RPS từ pha đầu đến pha cuối có số liệu: 28.89 → 263.79; p95 trong khoảng 430.0–3300.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 2398 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
