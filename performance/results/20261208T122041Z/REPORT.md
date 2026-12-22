# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `retry`
- Thời điểm UTC: 2026-12-08T12:22:50.354714+00:00
- Git commit: `9285df2cba877a19304c60b6066afd123437ac73`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản retry (CONC-03): mỗi đơn gửi xong lại gửi lần 2 với cùng Idempotency-Key, giả lập client timeout rồi gửi lại. Mọi người dùng ảo cùng mua 1 SKU, think time 0,5–1,5 s.
- Pha `retry_nokey_*` không gửi header (hành vi của `main`): mỗi lần gửi lại thành đơn thứ 2, Locust ghi lỗi `duplicate_order`. Pha `retry_key_*` gửi header: lần 2 phải là 200 + `Idempotent-Replayed`.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| retry_nokey_50 | 50 | 90 | 3821 | 1903 | 49.8 | 42.79 | 620.0 | 810.0 | 870.0 |
| retry_key_50 | 50 | 90 | 7012 | 0 | 0.0 | 78.49 | 76.0 | 290.0 | 370.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| retry_nokey_50 | 1000000 | 3862 | 3862 | 1918 | 996138 | 996138 | OK |
| retry_key_50 | 1000000 | 3532 | 3532 | 7012 | 996468 | 996468 | OK |

## Gửi lại cùng Idempotency-Key

`Key OK` = số request lần đầu thành công (mỗi request một key). Đúng khi số đơn trong DB bằng số key; cho phép dư tối đa bằng số user vì request đang chạy lúc Locust dừng vẫn có thể commit. Pha `nokey` là mốc trước cải tiến nên kỳ vọng ~2 đơn/key.

| Pha | Key OK | Đơn DB | Đơn dư | Đơn/key | Một đơn mỗi key |
|---|---:|---:|---:|---:|---|
| retry_nokey_50 | 1918 | 3862 | 1944 | 2.014 | KHÔNG |
| retry_key_50 | 3507 | 3532 | 25 | 1.007 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| retry_nokey_50 | 3855 | 763372 | 0 | 0 |
| retry_key_50 | 3405 | 468770 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 10833; tổng request thất bại: 1903.
- RPS từ pha đầu đến pha cuối có số liệu: 42.79 → 78.49; p95 trong khoảng 290.0–810.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Chi tiết theo từng API

Lấy từ `*_stats.csv` của Locust.

| Pha | API | Requests | Lỗi | RPS | p50 ms | p95 ms | p99 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| retry_nokey_50 | POST /api/orders (first) | 1918 | 0 | 21.48 | 610 | 810 | 880 |
| retry_nokey_50 | POST /api/orders (retry same key) | 1903 | 1903 | 21.31 | 620 | 810 | 870 |
| retry_key_50 | POST /api/orders (first) | 3507 | 0 | 39.26 | 170 | 320 | 390 |
| retry_key_50 | POST /api/orders (retry same key) | 3505 | 0 | 39.24 | 9 | 160 | 270 |

## Lỗi theo lý do

Lấy từ `*_failures.csv`.

| Pha | API | Lý do | Số lần |
|---|---|---|---:|
| retry_nokey_50 | POST /api/orders (retry same key) | CatchResponseError('duplicate_order') | 1903 |

## Tài nguyên theo pha

Trung bình / cao nhất của mọi mẫu trong `*_resources.csv`, gồm cả lúc khởi động. CPU tiến trình tính theo % của một lõi.

| Pha | `system_cpu_percent` | `api_cpu_percent` | `api_rss_mb` | `locust_cpu_percent` | `locust_rss_mb` | `mysqld_cpu_percent` | `mysqld_rss_mb` |
|---|---:|---:|---:|---:|---:|---:|---:|
| retry_nokey_50 | 38.9 / 71.9 | 93.8 / 232.9 | 572.7 / 591.0 | 14.5 / 99.9 | 61.9 / 66.6 | 25.7 / 28.5 | 417.7 / 422.5 |
| retry_key_50 | 39.9 / 64.3 | 80.1 / 181.9 | 624.3 / 652.8 | 22.6 / 99.5 | 59.8 / 71.4 | 34.0 / 38.0 | 459.3 / 463.1 |

## Tệp minh chứng

Các file dưới đây nằm trong [raw-evidence-sonha.tar.xz](../raw-evidence-sonha.tar.xz), thư mục `20261208T122041Z/`, trừ `api.log` và 2 file `*_locust.log` (chưa từng được commit).

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
