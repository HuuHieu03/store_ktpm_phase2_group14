# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `read_replica`
- Thời điểm UTC: 2026-12-15T19:29:21.993729+00:00
- Git commit: `5969512d63573e3740b772fb9ddaa165cd317d0e`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản read_replica (L9 phần 2): primary (3306) + replica (3307) như kịch bản replication. Mỗi cặp pha chạy cùng tải hai lần, tắt (`*_off_*`) rồi bật (`*_on_*`) đọc danh mục từ replica; runner khởi động lại API để đổi chế độ.
- Số SELECT lấy từ `performance_schema` của từng server, reset ngay trước pha và đọc ngay khi Locust dừng; chỉ đếm câu chạy trên `single_store_team`. "SELECT danh mục" = tìm kiếm (trang + đếm) và chi tiết sản phẩm; câu đọc `products` của luồng đặt hàng (`id IN (...)`, `FOR UPDATE`, đọc lại `stock_quantity`) đếm riêng và luôn chạy trên primary.
- Pha `degraded_*`: giữa pha runner `kill -9` primary rồi bật lại; lỗi đặt hàng trong khoảng đó là kỳ vọng.
- Pha `busy_*`: thêm sản phẩm `SEED-`, ghim primary vào 1 lõi, replica 1 lõi, API + Locust các lõi còn lại, để mô phỏng DB chính chạy trên máy riêng và đang bận vì tìm kiếm.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | 100 | 90 | 4225 | 0 | 0.0 | 47.35 | 3.0 | 110.0 | 130.0 |
| mixed_on_100 | 100 | 90 | 4256 | 0 | 0.0 | 47.68 | 4.0 | 110.0 | 140.0 |
| degraded_on_30 | 30 | 90 | 4406 | 73 | 1.66 | 49.41 | 5.0 | 40.0 | 10000.0 |
| degraded_off_30 | 30 | 90 | 3854 | 98 | 2.54 | 43.21 | 5.0 | 59.0 | 10000.0 |
| busy_off_30 | 30 | 90 | 1640 | 0 | 0.0 | 18.38 | 1500.0 | 2500.0 | 3200.0 |
| busy_on_30 | 30 | 90 | 2533 | 2 | 0.08 | 28.32 | 110.0 | 3000.0 | 4700.0 |

## Replication master–slave

`Bắt kịp` = thời gian replica cần để áp dụng hết những gì primary đã commit sau khi Locust dừng. `Checksum` so `CHECKSUM TABLE` của mọi bảng ứng dụng trên hai server sau khi bắt kịp.

| Pha | Mẫu | Trễ p50 ms | Trễ p95 ms | Trễ max ms | Bắt kịp ms | Checksum |
|---|---:|---:|---:|---:|---:|---|
| mixed_off_100 |  |  |  |  | 8 | khớp |
| mixed_on_100 |  |  |  |  | 9 | khớp |
| degraded_on_30 |  |  |  |  | 9 | khớp |
| degraded_off_30 |  |  |  |  | 8 | khớp |
| busy_off_30 |  |  |  |  | 8 | khớp |
| busy_on_30 |  |  |  |  | 9 | khớp |

## Đọc danh mục từ replica: SELECT trên từng server (AC-9)

`% replica` = phần SELECT danh mục chạy trên replica. CPU = trung bình % của một lõi trong pha.

| Pha | Replica | SELECT danh mục primary | SELECT danh mục replica | % replica | SELECT sản phẩm khi đặt hàng (primary) | CPU primary | CPU replica | CPU API | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | tắt | 24 | 0 | 0.0 | 448 | 4.7 | 3.3 | 82.2 | 110.0 |
| mixed_on_100 | bật | 0 | 24 | 100.0 | 422 | 5.2 | 3.3 | 98.1 | 110.0 |

## Xem sản phẩm khi mất DB chính (AC-7)

Tỉ lệ thành công tính trên từng request, trong khoảng từ lúc `kill -9` primary tới lúc primary chạy lại.

| Pha | Replica | Kill ở giây | Primary chết s | GET danh mục trong khoảng | Thành công % | Đặt hàng trong khoảng | Thành công % | GET danh mục ngoài khoảng, thành công % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| degraded_on_30 | bật | 30 | 34.0 | 528 | 100.0 | 61 | 0.0 | 100.0 |
| degraded_off_30 | tắt | 30 | 34.0 | 88 | 15.9 | 24 | 0.0 | 100.0 |

## DB chính bận: đặt hàng có nhanh hơn khi tìm kiếm chạy trên replica? (AC-10)

| Pha | Replica | Ghim CPU | p95 đặt hàng ms | p95 tìm kiếm ms | SELECT danh mục primary | SELECT danh mục replica | CPU primary | CPU replica |
|---|---|---|---:|---:|---:|---:|---:|---:|
| busy_off_30 | tắt | primary [0], replica [1] (đã xác nhận) | 1300.0 | 2900.0 | 1011 | 0 | 97.5 | 5.4 |
| busy_on_30 | bật | primary [0], replica [1] (đã xác nhận) | 190.0 | 4400.0 | 543 | 735 | 89.8 | 96.8 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 20914; tổng request thất bại: 173.
- RPS từ pha đầu đến pha cuối có số liệu: 47.35 → 28.32; p95 trong khoảng 40.0–3000.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | GET /api/orders/me | 420 | 0 | 4.71 | 11 | 24 | 34 |
| mixed_off_100 | GET /api/products | 2559 | 0 | 28.68 | 3 | 6 | 17 |
| mixed_off_100 | GET /api/products/{id} | 627 | 0 | 7.03 | 3 | 8 | 19 |
| mixed_off_100 | POST /api/auth/login | 395 | 0 | 4.43 | 110 | 150 | 170 |
| mixed_off_100 | POST /api/orders | 224 | 0 | 2.51 | 38 | 62 | 92 |
| mixed_on_100 | GET /api/orders/me | 417 | 0 | 4.67 | 17 | 42 | 80 |
| mixed_on_100 | GET /api/products | 2570 | 0 | 28.79 | 3 | 8 | 26 |
| mixed_on_100 | GET /api/products/{id} | 625 | 0 | 7.00 | 3 | 7 | 18 |
| mixed_on_100 | POST /api/auth/login | 433 | 0 | 4.85 | 110 | 150 | 190 |
| mixed_on_100 | POST /api/orders | 211 | 0 | 2.36 | 41 | 69 | 140 |
| degraded_on_30 | GET /api/products/search | 2506 | 0 | 28.10 | 5 | 7 | 10 |
| degraded_on_30 | GET /api/products/{id} | 1258 | 0 | 14.11 | 3 | 4 | 8 |
| degraded_on_30 | POST /api/orders | 642 | 73 | 7.20 | 35 | 10000 | 10000 |
| degraded_off_30 | GET /api/products/search | 2191 | 58 | 24.57 | 5 | 17 | 10000 |
| degraded_off_30 | GET /api/products/{id} | 1089 | 16 | 12.21 | 3 | 9 | 10000 |
| degraded_off_30 | POST /api/orders | 574 | 24 | 6.44 | 41 | 730 | 10000 |
| busy_off_30 | GET /api/products/search (busy) | 974 | 0 | 10.91 | 1700 | 2900 | 3300 |
| busy_off_30 | POST /api/orders | 666 | 0 | 7.46 | 960 | 1300 | 1700 |
| busy_on_30 | GET /api/products/search (busy) | 652 | 2 | 7.29 | 2500 | 4400 | 9100 |
| busy_on_30 | POST /api/orders | 1881 | 0 | 21.03 | 100 | 190 | 310 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| degraded_on_30 | POST /api/orders | CatchResponseError('503') | 2 |
| degraded_on_30 | POST /api/orders | CatchResponseError('0') | 71 |
| degraded_off_30 | GET /api/products/search | CatchResponseError('500') | 5 |
| degraded_off_30 | GET /api/products/{id} | CatchResponseError('0') | 16 |
| degraded_off_30 | POST /api/orders | CatchResponseError('503') | 2 |
| degraded_off_30 | GET /api/products/search | CatchResponseError('0') | 53 |
| degraded_off_30 | POST /api/orders | CatchResponseError('500') | 1 |
| degraded_off_30 | POST /api/orders | CatchResponseError('0') | 21 |
| busy_on_30 | GET /api/products/search (busy) | ReadTimeout(ReadTimeoutError("HTTPConnectionPool(host='127.0.0.1', port=18080): Read timed out. (read timeout=30)")) | 1 |
| busy_on_30 | GET /api/products/search (busy) | HTTPError('500 Server Error:  for url: GET /api/products/search (busy)') | 1 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` | `mysqld_2_cpu_percent` | `mysqld_2_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | 28.5 / 49.7 | 82.2 / 165.4 | 566.6 / 602.4 | 12.5 / 99.9 | 60.3 / 68.8 | 4.7 / 7.5 | 416.5 / 417.0 | 3.3 / 6.0 | 440.6 / 440.9 |
| mixed_on_100 | 32.7 / 50.2 | 98.1 / 167.9 | 510.5 / 628.2 | 12.6 / 99.4 | 60.5 / 69.1 | 5.2 / 8.0 | 423.0 / 423.3 | 3.3 / 5.5 | 442.7 / 442.9 |
| degraded_on_30 | 18.9 / 37.0 | 33.1 / 85.0 | 540.7 / 551.1 | 13.3 / 99.4 | 59.2 / 68.5 | 8.6 / 12.5 | 423.7 / 424.0 | 8.5 / 24.0 | 444.8 / 445.5 |
| degraded_off_30 | 23.1 / 56.7 | 54.0 / 170.4 | 614.0 / 658.0 | 12.1 / 99.5 | 59.4 / 68.5 | 6.3 / 16.0 | 218.8 / 453.6 | 4.4 / 8.5 | 446.4 / 446.8 |
| busy_off_30 | 38.7 / 45.4 | 25.9 / 56.0 | 658.0 / 662.8 | 7.1 / 99.4 | 58.7 / 66.6 | 97.5 / 100.5 | 429.3 / 429.9 | 5.4 / 7.5 | 474.5 / 474.9 |
| busy_on_30 | 75.2 / 86.4 | 83.4 / 134.4 | 574.8 / 678.1 | 10.7 / 99.4 | 58.9 / 69.5 | 89.8 / 99.4 | 471.2 / 476.9 | 96.8 / 99.9 | 513.1 / 517.2 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261215T192700Z_read_replica/`.

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; read_replica: `degraded_*_events.tsv`, `api_read_replica_*.log`, `replica_mysqld.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
