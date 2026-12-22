# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `hotspot`
- Thời điểm UTC: 2026-11-22T09:06:59.734334+00:00
- Git commit: `58af98f832a990599e2d4c49e319906f23551480`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.5
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản hotspot: mọi người dùng ảo cùng đặt 1 SKU (quantity 1), không think time.
- Mỗi pha dùng một SKU nóng mới; pha `oversell_*` có tồn kho nhỏ nên lỗi `out_of_stock` là kỳ vọng, không phải lỗi hệ thống.
- Locust trả exit code 1 khi có request thất bại; đọc `*_failures.csv` để phân loại.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hotspot_10 | 10 | 60 | 7039 | 5789 | 82.24 | 118.58 | 71.0 | 160.0 | 220.0 |
| hotspot_50 | 50 | 60 | 11965 | 10492 | 87.69 | 201.41 | 220.0 | 340.0 | 430.0 |
| hotspot_100 | 100 | 90 | 19820 | 17479 | 88.19 | 221.15 | 430.0 | 560.0 | 830.0 |
| hotspot_200 | 200 | 90 | 18597 | 16415 | 88.27 | 207.56 | 930.0 | 1300.0 | 1800.0 |
| oversell_100 | 100 | 60 | 29382 | 29082 | 98.98 | 494.9 | 110.0 | 310.0 | 480.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| hotspot_10 | 1000000 | 1259 | 1259 | 1250 | 998741 | 998741 | OK |
| hotspot_50 | 1000000 | 1490 | 1490 | 1473 | 998510 | 998510 | OK |
| hotspot_100 | 1000000 | 2355 | 2355 | 2341 | 997645 | 997645 | OK |
| hotspot_200 | 1000000 | 2209 | 2209 | 2182 | 997791 | 997791 | OK |
| oversell_100 | 300 | 300 | 300 | 300 | 0 | 0 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| hotspot_10 | 13385 | 174987 | 0 | 5827 |
| hotspot_50 | 22065 | 203900 | 0 | 10581 |
| hotspot_100 | 36080 | 298328 | 0 | 17583 |
| hotspot_200 | 34209 | 294610 | 0 | 16608 |
| oversell_100 | 4732 | 43598 | 0 | 2256 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 86803; tổng request thất bại: 79257.
- RPS từ pha đầu đến pha cuối có số liệu: 118.58 → 494.9; p95 trong khoảng 160.0–1300.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| hotspot_10 | POST /api/orders (hotspot) | 7039 | 5789 | 118.58 | 71 | 160 | 220 |
| hotspot_50 | POST /api/orders (hotspot) | 11965 | 10492 | 201.41 | 220 | 340 | 430 |
| hotspot_100 | POST /api/orders (hotspot) | 19820 | 17479 | 221.15 | 430 | 560 | 830 |
| hotspot_200 | POST /api/orders (hotspot) | 18597 | 16415 | 207.56 | 930 | 1300 | 1800 |
| oversell_100 | POST /api/orders (hotspot) | 29382 | 29082 | 494.90 | 110 | 310 | 480 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| hotspot_10 | POST /api/orders (hotspot) | CatchResponseError('lock_conflict') | 5789 |
| hotspot_50 | POST /api/orders (hotspot) | CatchResponseError('lock_conflict') | 10492 |
| hotspot_100 | POST /api/orders (hotspot) | CatchResponseError('lock_conflict') | 17479 |
| hotspot_200 | POST /api/orders (hotspot) | CatchResponseError('lock_conflict') | 16415 |
| oversell_100 | POST /api/orders (hotspot) | CatchResponseError('lock_conflict') | 2256 |
| oversell_100 | POST /api/orders (hotspot) | CatchResponseError('out_of_stock') | 26826 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|
| hotspot_10 | 81.6 / 97.0 | 220.1 / 308.3 | 501.3 / 629.3 | 31.2 / 99.4 | 57.6 / 67.7 | 52.3 / 70.5 | 415.9 / 417.6 |
| hotspot_50 | 66.8 / 90.4 | 119.2 / 242.2 | 529.3 / 541.9 | 48.7 / 99.4 | 59.0 / 60.3 | 77.0 / 91.9 | 419.0 / 421.4 |
| hotspot_100 | 62.5 / 68.5 | 90.9 / 110.4 | 553.6 / 554.3 | 51.4 / 98.9 | 62.6 / 66.1 | 84.6 / 91.9 | 423.9 / 425.2 |
| hotspot_200 | 61.9 / 70.1 | 90.2 / 120.4 | 593.7 / 605.7 | 50.1 / 99.4 | 68.2 / 69.7 | 83.0 / 92.0 | 426.9 / 428.6 |
| oversell_100 | 61.6 / 70.9 | 105.7 / 143.9 | 610.8 / 612.5 | 78.3 / 98.9 | 61.8 / 63.2 | 52.3 / 85.8 | 429.0 / 429.1 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261122T090451Z/`.

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 52855 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
