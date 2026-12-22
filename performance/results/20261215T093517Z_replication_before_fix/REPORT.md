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

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`; replication: `*_replication.csv`, `failover_*_acks.tsv`, `api_after_failover.log`, `replica_mysqld.log`.

- Quét api.log: 138 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
