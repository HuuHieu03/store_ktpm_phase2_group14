# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `replication`
- Thời điểm UTC: 2026-12-15T09:37:48.160728+00:00
- Git commit: `e3880484efe77b0792e50cbb4c286c3ae1c5d0ab`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản replication (L9): MySQL primary (cổng 3306) + replica (cổng 3307) chạy **trên cùng máy** với API và Locust, chép bất đồng bộ bằng binlog + GTID. API chỉ đọc/ghi primary.
- Độ trễ replica đo bằng heartbeat: runner ghi một mốc mới lên primary mỗi 100 ms, mỗi 500 ms đọc mốc trên replica; trễ = mốc cũ nhất replica chưa áp dụng đã chờ bao lâu (0 = replica có mốc mới nhất). Replica tranh CPU với API, primary và Locust.
- Pha `failover_*`: giữa pha runner `kill -9` primary, nâng replica lên (`STOP REPLICA; RESET REPLICA ALL`; tắt `read_only`) rồi khởi động lại API trỏ sang replica. Lỗi trong khoảng gián đoạn là kỳ vọng, và `api.log` (API cũ) có lỗi `Communications link failure` sau lúc kill; API mới ghi vào `api_after_failover.log`.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | 100 | 90 | 4263 | 0 | 0.0 | 47.75 | 4.0 | 120.0 | 140.0 |
| repl_hotspot_100 | 100 | 60 | 1598 | 0 | 0.0 | 27.03 | 3600.0 | 4100.0 | 4200.0 |
| backup_off_30 | 30 | 60 | 861 | 0 | 0.0 | 14.58 | 3.0 | 110.0 | 120.0 |
| backup_on_30 | 30 | 60 | 861 | 0 | 0.0 | 14.56 | 3.0 | 110.0 | 120.0 |
| failover_30 | 30 | 120 | 8305 | 2441 | 29.39 | 69.49 | 52.0 | 150.0 | 300.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| repl_hotspot_100 | 1000000 | 1711 | 1711 | 1598 | 998289 | 998289 | OK |
| repl_hotspot_100 (replica) | 1000000 | 1711 | 1711 | 1598 | 998289 | 998289 | OK |

## Replication master–slave

`Bắt kịp` = thời gian replica cần để áp dụng hết những gì primary đã commit sau khi Locust dừng. `Checksum` so `CHECKSUM TABLE` của mọi bảng ứng dụng trên hai server sau khi bắt kịp.

| Pha | Mẫu | Trễ p50 ms | Trễ p95 ms | Trễ max ms | Bắt kịp ms | Checksum |
|---|---:|---:|---:|---:|---:|---|
| repl_mixed_100 | 185 | 0.6 | 1.3 | 100.8 | 11 | khớp |
| repl_hotspot_100 | 125 | 0.7 | 101.1 | 201.3 | 11 | khớp |
| backup_off_30 | 125 | 0.6 | 1.1 | 1.5 | 11 | khớp |
| backup_on_30 | 127 | 0.6 | 1.1 | 2.3 | 11 | khớp |

## Backup trên replica khi đang có tải

`mysqldump --single-transaction` chạy liên tục trên replica trong suốt pha. So p95 của API với pha cùng tải nhưng không backup để thấy backup có làm chậm phía khách hay không.

| Pha | Số lần dump | TB giây | Max giây | Dung lượng byte | p95 không backup ms | p95 có backup ms |
|---|---:|---:|---:|---:|---:|---:|
| backup_on_30 | 30 | 0.13 | 0.16 | 208034 | 110.0 | 110.0 |

## Khôi phục từ backup

- Dump replica lúc không tải: 208114 byte, 0.12 s (1996 đơn).
- Khôi phục vào schema trống: 4.46 s.
- Checksum mọi bảng sau khôi phục: khớp với replica.

## Failover: mất primary giữa lúc đặt hàng

`RTO` = từ lúc `kill -9` primary tới đơn 201 đầu tiên sau đó. `Mất` = đơn đã trả 201 trước lúc kill nhưng không có trên replica được nâng lên (RPO, tính bằng số đơn). Chép bất đồng bộ nên `Mất` > 0 là có thể, không phải lỗi của runner.

| Pha | Kill sau giây | Nâng replica s | API sẵn sàng s | RTO s | 201 trước kill | Mất | 201 sau kill | Kho sau failover | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| failover_30 | 40 | 0.21 | 33.89 | 0.0 | 2500 | 0 | 3381 | OK (100 SP) | OK |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 15888; tổng request thất bại: 2441.
- RPS từ pha đầu đến pha cuối có số liệu: 47.75 → 69.49; p95 trong khoảng 110.0–4100.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | GET /api/orders/me | 462 | 0 | 5.17 | 12 | 25 | 40 |
| repl_mixed_100 | GET /api/products | 2540 | 0 | 28.45 | 4 | 8 | 23 |
| repl_mixed_100 | GET /api/products/{id} | 602 | 0 | 6.74 | 4 | 8 | 18 |
| repl_mixed_100 | POST /api/auth/login | 451 | 0 | 5.05 | 120 | 150 | 190 |
| repl_mixed_100 | POST /api/orders | 208 | 0 | 2.33 | 47 | 69 | 100 |
| repl_hotspot_100 | POST /api/orders (hotspot) | 1598 | 0 | 27.03 | 3600 | 4100 | 4200 |
| backup_off_30 | GET /api/orders/me | 78 | 0 | 1.32 | 48 | 60 | 67 |
| backup_off_30 | GET /api/products | 549 | 0 | 9.29 | 3 | 5 | 9 |
| backup_off_30 | GET /api/products/{id} | 109 | 0 | 1.85 | 3 | 5 | 10 |
| backup_off_30 | POST /api/auth/login | 87 | 0 | 1.47 | 110 | 120 | 130 |
| backup_off_30 | POST /api/orders | 38 | 0 | 0.64 | 37 | 56 | 58 |
| backup_on_30 | GET /api/orders/me | 109 | 0 | 1.84 | 41 | 53 | 59 |
| backup_on_30 | GET /api/products | 480 | 0 | 8.12 | 3 | 5 | 10 |
| backup_on_30 | GET /api/products/{id} | 141 | 0 | 2.38 | 3 | 7 | 10 |
| backup_on_30 | POST /api/auth/login | 92 | 0 | 1.56 | 110 | 130 | 130 |
| backup_on_30 | POST /api/orders | 39 | 0 | 0.66 | 39 | 55 | 58 |
| failover_30 | POST /api/orders (failover) | 8305 | 2441 | 69.49 | 52 | 150 | 300 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| failover_30 | POST /api/orders (failover) | ConnectionRefusedError(111, 'Connection refused') | 2411 |
| failover_30 | POST /api/orders (failover) | CatchResponseError('500 DATABASE_ERROR') | 3 |
| failover_30 | POST /api/orders (failover) | CatchResponseError('503 SERVICE_BUSY') | 7 |
| failover_30 | POST /api/orders (failover) | ReadTimeout(ReadTimeoutError("HTTPConnectionPool(host='127.0.0.1', port=18080): Read timed out. (read timeout=10)")) | 9 |
| failover_30 | POST /api/orders (failover) | RemoteDisconnected('Remote end closed connection without response') | 11 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` | `mysqld_2_cpu_percent` | `mysqld_2_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| repl_mixed_100 | 37.0 / 58.9 | 97.4 / 187.4 | 680.0 / 722.9 | 13.8 / 99.9 | 59.7 / 60.7 | 9.4 / 11.0 | 416.1 / 416.6 | 7.9 / 8.5 | 440.5 / 440.8 |
| repl_hotspot_100 | 36.8 / 50.4 | 68.2 / 119.9 | 753.8 / 767.2 | 12.4 / 99.9 | 61.5 / 63.1 | 24.2 / 27.0 | 419.9 / 420.9 | 15.1 / 17.0 | 443.1 / 444.4 |
| backup_off_30 | 18.9 / 35.7 | 29.7 / 63.0 | 755.2 / 756.1 | 8.2 / 99.4 | 57.1 / 58.3 | 9.6 / 12.0 | 422.0 / 422.1 | 8.2 / 9.5 | 446.1 / 446.3 |
| backup_on_30 | 21.5 / 40.5 | 29.4 / 102.4 | 757.5 / 762.5 | 8.4 / 99.4 | 57.2 / 58.4 | 10.2 / 13.5 | 422.6 / 422.8 | 12.6 / 15.0 | 459.9 / 462.8 |
| failover_30 | 60.9 / 99.0 | 64.1 / 180.8 | 682.8 / 758.9 | 20.5 / 98.9 | 58.8 / 71.3 | 39.9 / 46.0 | 450.1 / 475.5 | 34.6 / 61.5 | 470.1 / 475.4 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261215T093517Z_replication_before_fix/`.

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; replication: `*_replication.csv`, `failover_*_acks.tsv`, `api_after_failover.log`, `replica_mysqld.log`.

- Quét api.log: 138 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
