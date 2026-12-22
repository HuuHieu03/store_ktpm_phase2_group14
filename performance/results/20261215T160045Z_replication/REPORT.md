# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `replication`
- Thời điểm UTC: 2026-12-15T16:02:43.797229+00:00
- Git commit: `b300b7b1a55a614af7a07aa00991545e80a7ce60`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản replication (L9): MySQL primary (cổng 3306) + replica (cổng 3307) chạy **trên cùng máy** với API và Locust, chép bất đồng bộ bằng binlog + GTID. API chỉ đọc/ghi primary.
- Độ trễ replica đo bằng heartbeat: runner ghi một mốc mới lên primary mỗi 100 ms, mỗi 500 ms đọc mốc trên replica; trễ = mốc cũ nhất replica chưa áp dụng đã chờ bao lâu (0 = replica có mốc mới nhất). Replica tranh CPU với API, primary và Locust.
- Pha `failover_*`: giữa pha runner `kill -9` primary, nâng replica lên (dừng nhận binlog, áp dụng hết relay log đã nhận, rồi mới `RESET REPLICA ALL` và tắt `read_only`) rồi khởi động lại API trỏ sang replica. Lỗi trong khoảng gián đoạn là kỳ vọng, và `api.log` (API cũ) có lỗi `Communications link failure` sau lúc kill; API mới ghi vào `api_after_failover.log`.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | 100 | 90 | 4266 | 0 | 0.0 | 47.85 | 3.0 | 83.0 | 95.0 |
| repl_hotspot_100 | 100 | 60 | 2256 | 0 | 0.0 | 38.19 | 2600.0 | 2700.0 | 2800.0 |
| backup_off_30 | 30 | 60 | 867 | 0 | 0.0 | 14.69 | 2.0 | 80.0 | 84.0 |
| backup_on_30 | 30 | 60 | 869 | 0 | 0.0 | 14.72 | 2.0 | 81.0 | 86.0 |
| failover_30 | 30 | 120 | 8937 | 1862 | 20.83 | 74.97 | 28.0 | 62.0 | 120.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| repl_hotspot_100 | 1000000 | 2381 | 2381 | 2256 | 997619 | 997619 | OK |
| repl_hotspot_100 (replica) | 1000000 | 2381 | 2381 | 2256 | 997619 | 997619 | OK |

## Replication master–slave

`Bắt kịp` = thời gian replica cần để áp dụng hết những gì primary đã commit sau khi Locust dừng. `Checksum` so `CHECKSUM TABLE` của mọi bảng ứng dụng trên hai server sau khi bắt kịp.

| Pha | Mẫu | Trễ p50 ms | Trễ p95 ms | Trễ max ms | Bắt kịp ms | Checksum |
|---|---:|---:|---:|---:|---:|---|
| repl_mixed_100 | 183 | 0.5 | 0.8 | 2.3 | 7 | khớp |
| repl_hotspot_100 | 124 | 0.4 | 0.8 | 100.9 | 6 | khớp |
| backup_off_30 | 123 | 0.4 | 0.7 | 0.9 | 6 | khớp |
| backup_on_30 | 124 | 0.4 | 0.7 | 0.9 | 6 | khớp |

## Backup trên replica khi đang có tải

`mysqldump --single-transaction` chạy liên tục trên replica trong suốt pha. So p95 của API với pha cùng tải nhưng không backup để thấy backup có làm chậm phía khách hay không.

| Pha | Số lần dump | TB giây | Max giây | Dung lượng byte | p95 không backup ms | p95 có backup ms |
|---|---:|---:|---:|---:|---:|---:|
| backup_on_30 | 30 | 0.08 | 0.1 | 271317 | 80.0 | 81.0 |

## Khôi phục từ backup

- Dump replica lúc không tải: 271391 byte, 0.07 s (2703 đơn).
- Khôi phục vào schema trống: 3.64 s.
- Checksum mọi bảng sau khôi phục: khớp với replica.

## Failover: mất primary giữa lúc đặt hàng

`RTO` = từ lúc `kill -9` primary tới đơn 201 đầu tiên của API mới. `Tồn đọng` = số giao dịch replica đã nhận nhưng chưa áp dụng lúc bắt đầu nâng (replica chậm bao nhiêu), `Áp dụng nốt` = thời gian áp dụng hết chúng trước khi reset. `Mất` = đơn API cũ đã trả 201 nhưng không có trên replica được nâng lên, đếm ngay sau khi nâng, trước khi API mới ghi gì (RPO, tính bằng số đơn). `Cấp lại` = mã đơn trả 201 hai lần: primary mới cấp lại mã của một đơn nó không nhận được, dấu hiệu mất đơn độc lập với cột `Mất`. Chép bất đồng bộ nên `Mất` > 0 là có thể khi primary chết trước khi kịp gửi binlog.

| Pha | Kill sau giây | Tồn đọng | Áp dụng nốt s | Nâng replica s | API sẵn sàng s | RTO s | 201 từ primary cũ | Mất | Cấp lại | 201 sau failover | Kho sau failover | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| failover_30 | 40 | 0 | 0.06 | 0.23 | 25.5 | 25.95 | 2751 | 0 | 0 | 4370 | OK (100 SP) | OK |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 17195; tổng request thất bại: 1862.
- RPS từ pha đầu đến pha cuối có số liệu: 47.85 → 74.97; p95 trong khoảng 62.0–2700.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | GET /api/orders/me | 427 | 0 | 4.79 | 7 | 16 | 25 |
| repl_mixed_100 | GET /api/products | 2539 | 0 | 28.48 | 2 | 4 | 14 |
| repl_mixed_100 | GET /api/products/{id} | 652 | 0 | 7.31 | 2 | 4 | 8 |
| repl_mixed_100 | POST /api/auth/login | 428 | 0 | 4.80 | 83 | 98 | 110 |
| repl_mixed_100 | POST /api/orders | 220 | 0 | 2.47 | 31 | 47 | 61 |
| repl_hotspot_100 | POST /api/orders (hotspot) | 2256 | 0 | 38.19 | 2600 | 2700 | 2800 |
| backup_off_30 | GET /api/orders/me | 70 | 0 | 1.19 | 19 | 27 | 31 |
| backup_off_30 | GET /api/products | 496 | 0 | 8.40 | 2 | 3 | 6 |
| backup_off_30 | GET /api/products/{id} | 148 | 0 | 2.51 | 2 | 4 | 7 |
| backup_off_30 | POST /api/auth/login | 94 | 0 | 1.59 | 80 | 89 | 110 |
| backup_off_30 | POST /api/orders | 59 | 0 | 1.00 | 22 | 31 | 40 |
| backup_on_30 | GET /api/orders/me | 97 | 0 | 1.64 | 18 | 20 | 25 |
| backup_on_30 | GET /api/products | 523 | 0 | 8.86 | 2 | 3 | 5 |
| backup_on_30 | GET /api/products/{id} | 122 | 0 | 2.07 | 2 | 3 | 5 |
| backup_on_30 | POST /api/auth/login | 85 | 0 | 1.44 | 81 | 89 | 95 |
| backup_on_30 | POST /api/orders | 42 | 0 | 0.71 | 24 | 33 | 110 |
| failover_30 | POST /api/orders (failover) | 8937 | 1862 | 74.97 | 28 | 62 | 120 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| failover_30 | POST /api/orders (failover) | ConnectionRefusedError(111, 'Connection refused') | 1832 |
| failover_30 | POST /api/orders (failover) | CatchResponseError('500 DATABASE_ERROR') | 8 |
| failover_30 | POST /api/orders (failover) | CatchResponseError('503 SERVICE_BUSY') | 2 |
| failover_30 | POST /api/orders (failover) | ReadTimeout(ReadTimeoutError("HTTPConnectionPool(host='127.0.0.1', port=18080): Read timed out. (read timeout=10)")) | 9 |
| failover_30 | POST /api/orders (failover) | RemoteDisconnected('Remote end closed connection without response') | 11 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` | `mysqld_2_cpu_percent` | `mysqld_2_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | 25.7 / 39.6 | 65.5 / 110.5 | 550.0 / 724.4 | 9.4 / 94.4 | 60.3 / 60.6 | 6.0 / 8.0 | 416.5 / 416.9 | 5.0 / 6.0 | 440.3 / 440.6 |
| repl_hotspot_100 | 30.0 / 37.5 | 51.9 / 85.9 | 538.7 / 543.4 | 10.8 / 93.5 | 62.5 / 63.1 | 20.3 / 22.5 | 420.1 / 421.5 | 11.8 / 13.0 | 443.3 / 445.0 |
| backup_off_30 | 11.6 / 29.6 | 18.5 / 35.5 | 544.7 / 545.2 | 5.3 / 91.0 | 57.9 / 58.2 | 4.8 / 6.0 | 422.8 / 423.0 | 4.1 / 4.5 | 446.9 / 447.1 |
| backup_on_30 | 13.3 / 32.3 | 18.8 / 74.5 | 567.1 / 579.4 | 5.6 / 94.5 | 56.1 / 58.2 | 5.1 / 7.0 | 423.8 / 424.1 | 6.5 / 7.5 | 460.6 / 463.5 |
| failover_30 | 40.0 / 91.6 | 34.0 / 67.5 | 589.0 / 601.6 | 14.3 / 83.5 | 58.7 / 59.3 | 27.9 / 32.5 | 452.8 / 477.1 | 23.9 / 41.5 | 472.5 / 478.6 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261215T160045Z_replication/`.

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; replication: `*_replication.csv`, `failover_*_acks.tsv`, `api_after_failover.log`, `replica_mysqld.log`.

- Quét api.log: 209 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
