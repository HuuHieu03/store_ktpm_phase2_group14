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

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; read_replica: `degraded_*_events.tsv`, `api_read_replica_*.log`, `replica_mysqld.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
