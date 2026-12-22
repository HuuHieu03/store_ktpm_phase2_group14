# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `read_replica`
- Thời điểm UTC: 2026-12-15T18:42:05.638718+00:00
- Git commit: `23a3b2021be71b93a5c6b24a37cb58ccd28e87e7`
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
| mixed_off_100 | 100 | 90 | 4274 | 0 | 0.0 | 47.91 | 3.0 | 110.0 | 130.0 |
| mixed_on_100 | 100 | 90 | 4284 | 0 | 0.0 | 48.02 | 3.0 | 110.0 | 140.0 |
| degraded_on_30 | 30 | 90 | 4437 | 72 | 1.62 | 49.75 | 4.0 | 41.0 | 10000.0 |
| degraded_off_30 | 30 | 90 | 3873 | 95 | 2.45 | 43.41 | 5.0 | 54.0 | 10000.0 |
| busy_off_30 | 30 | 90 | 3006 | 0 | 0.0 | 33.63 | 690.0 | 1300.0 | 1600.0 |
| busy_on_30 | 30 | 90 | 2045 | 348 | 17.02 | 22.8 | 390.0 | 3300.0 | 5300.0 |

## Replication master–slave

`Bắt kịp` = thời gian replica cần để áp dụng hết những gì primary đã commit sau khi Locust dừng. `Checksum` so `CHECKSUM TABLE` của mọi bảng ứng dụng trên hai server sau khi bắt kịp.

| Pha | Mẫu | Trễ p50 ms | Trễ p95 ms | Trễ max ms | Bắt kịp ms | Checksum |
|---|---:|---:|---:|---:|---:|---|
| mixed_off_100 |  |  |  |  | 8 | khớp |
| mixed_on_100 |  |  |  |  | 8 | khớp |
| degraded_on_30 |  |  |  |  | 9 | khớp |
| degraded_off_30 |  |  |  |  | 8 | khớp |
| busy_off_30 |  |  |  |  | 9 | khớp |
| busy_on_30 |  |  |  |  | 9 | khớp |

## Đọc danh mục từ replica: SELECT trên từng server (AC-9)

`% replica` = phần SELECT danh mục chạy trên replica. CPU = trung bình % của một lõi trong pha.

| Pha | Replica | SELECT danh mục primary | SELECT danh mục replica | % replica | SELECT sản phẩm khi đặt hàng (primary) | CPU primary | CPU replica | CPU API | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | tắt | 24 | 0 | 0.0 | 376 | 4.1 | 3.0 | 79.8 | 110.0 |
| mixed_on_100 | bật | 0 | 24 | 100.0 | 418 | 4.7 | 3.2 | 92.6 | 110.0 |

## Xem sản phẩm khi mất DB chính (AC-7)

Tỉ lệ thành công tính trên từng request, trong khoảng từ lúc `kill -9` primary tới lúc primary chạy lại.

| Pha | Replica | Kill ở giây | Primary chết s | GET danh mục trong khoảng | Thành công % | Đặt hàng trong khoảng | Thành công % | GET danh mục ngoài khoảng, thành công % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| degraded_on_30 | bật | 30 | 34.0 | 573 | 100.0 | 63 | 0.0 | 100.0 |
| degraded_off_30 | tắt | 30 | 34.0 | 93 | 17.2 | 18 | 0.0 | 100.0 |

## DB chính bận: đặt hàng có nhanh hơn khi tìm kiếm chạy trên replica? (AC-10)

| Pha | Replica | Ghim CPU | p95 đặt hàng ms | p95 tìm kiếm ms | SELECT danh mục primary | SELECT danh mục replica | CPU primary | CPU replica |
|---|---|---|---:|---:|---:|---:|---:|---:|
| busy_off_30 | tắt | primary [0], replica [1] | 970.0 | 1400.0 | 2026 | 0 | 324.1 | 6.4 |
| busy_on_30 | bật | primary [0], replica [1] | 530.0 | 4500.0 | 799 | 1027 | 132.6 | 164.0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 21919; tổng request thất bại: 515.
- RPS từ pha đầu đến pha cuối có số liệu: 47.91 → 22.8; p95 trong khoảng 41.0–3300.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | GET /api/orders/me | 426 | 0 | 4.78 | 10 | 18 | 32 |
| mixed_off_100 | GET /api/products | 2608 | 0 | 29.23 | 3 | 5 | 18 |
| mixed_off_100 | GET /api/products/{id} | 641 | 0 | 7.19 | 3 | 6 | 20 |
| mixed_off_100 | POST /api/auth/login | 411 | 0 | 4.61 | 110 | 130 | 150 |
| mixed_off_100 | POST /api/orders | 188 | 0 | 2.11 | 35 | 52 | 71 |
| mixed_on_100 | GET /api/orders/me | 418 | 0 | 4.69 | 15 | 45 | 84 |
| mixed_on_100 | GET /api/products | 2579 | 0 | 28.91 | 3 | 7 | 22 |
| mixed_on_100 | GET /api/products/{id} | 664 | 0 | 7.44 | 3 | 6 | 20 |
| mixed_on_100 | POST /api/auth/login | 415 | 0 | 4.65 | 110 | 150 | 190 |
| mixed_on_100 | POST /api/orders | 208 | 0 | 2.33 | 38 | 66 | 120 |
| degraded_on_30 | GET /api/products/search | 2571 | 0 | 28.83 | 5 | 7 | 12 |
| degraded_on_30 | GET /api/products/{id} | 1271 | 0 | 14.25 | 3 | 4 | 7 |
| degraded_on_30 | POST /api/orders | 595 | 72 | 6.67 | 36 | 10000 | 10000 |
| degraded_off_30 | GET /api/products/search | 2181 | 61 | 24.45 | 5 | 16 | 10000 |
| degraded_off_30 | GET /api/products/{id} | 1118 | 16 | 12.53 | 3 | 7 | 10000 |
| degraded_off_30 | POST /api/orders | 574 | 18 | 6.43 | 40 | 110 | 10000 |
| busy_off_30 | GET /api/products/search (busy) | 2036 | 0 | 22.78 | 830 | 1400 | 1700 |
| busy_off_30 | POST /api/orders | 970 | 0 | 10.85 | 530 | 970 | 1100 |
| busy_on_30 | GET /api/products/search (busy) | 709 | 348 | 7.90 | 2200 | 4500 | 7200 |
| busy_on_30 | POST /api/orders | 1336 | 0 | 14.89 | 280 | 530 | 640 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| degraded_on_30 | POST /api/orders | CatchResponseError('503') | 2 |
| degraded_on_30 | POST /api/orders | CatchResponseError('0') | 70 |
| degraded_off_30 | GET /api/products/search | CatchResponseError('500') | 4 |
| degraded_off_30 | GET /api/products/{id} | CatchResponseError('0') | 16 |
| degraded_off_30 | GET /api/products/search | CatchResponseError('0') | 57 |
| degraded_off_30 | POST /api/orders | CatchResponseError('500') | 1 |
| degraded_off_30 | POST /api/orders | CatchResponseError('0') | 17 |
| busy_on_30 | GET /api/products/search (busy) | ReadTimeout(ReadTimeoutError("HTTPConnectionPool(host='127.0.0.1', port=18080): Read timed out. (read timeout=30)")) | 1 |
| busy_on_30 | GET /api/products/search (busy) | HTTPError('500 Server Error:  for url: GET /api/products/search (busy)') | 347 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` | `mysqld_2_cpu_percent` | `mysqld_2_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mixed_off_100 | 26.8 / 39.3 | 79.8 / 131.4 | 529.3 / 552.2 | 11.5 / 99.4 | 60.3 / 68.7 | 4.1 / 6.0 | 416.4 / 416.7 | 3.0 / 5.5 | 440.5 / 440.8 |
| mixed_on_100 | 30.4 / 50.7 | 92.6 / 172.4 | 602.2 / 618.1 | 11.9 / 99.4 | 60.2 / 68.9 | 4.7 / 7.0 | 423.8 / 424.1 | 3.2 / 6.0 | 442.5 / 442.9 |
| degraded_on_30 | 18.2 / 38.0 | 33.6 / 85.4 | 621.8 / 654.8 | 12.9 / 99.5 | 59.1 / 70.1 | 8.1 / 11.0 | 396.6 / 425.3 | 8.2 / 21.5 | 444.3 / 445.0 |
| degraded_off_30 | 22.4 / 58.2 | 53.0 / 172.9 | 532.0 / 672.5 | 11.8 / 100.0 | 59.0 / 68.1 | 6.1 / 14.5 | 218.8 / 453.5 | 4.6 / 9.0 | 446.0 / 446.5 |
| busy_off_30 | 97.7 / 100.0 | 35.8 / 68.7 | 581.6 / 589.6 | 11.2 / 99.5 | 58.4 / 59.6 | 324.1 / 359.3 | 431.0 / 431.8 | 6.4 / 8.5 | 474.2 / 475.9 |
| busy_on_30 | 98.0 / 100.0 | 71.5 / 136.9 | 569.0 / 696.4 | 9.3 / 99.5 | 58.9 / 66.8 | 132.6 / 210.8 | 471.4 / 476.8 | 164.0 / 259.8 | 513.8 / 516.5 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261215T183932Z_read_replica_before_fix/`.

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; read_replica: `degraded_*_events.tsv`, `api_read_replica_*.log`, `replica_mysqld.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
