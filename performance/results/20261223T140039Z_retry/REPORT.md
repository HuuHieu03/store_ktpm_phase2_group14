# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `retry`
- Thời điểm UTC: 2026-12-23T14:02:47.191804+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef`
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
| retry_nokey_50 | 50 | 90 | 3389 | 1688 | 49.81 | 37.97 | 750.0 | 1100.0 | 1200.0 |
| retry_key_50 | 50 | 90 | 6320 | 0 | 0.0 | 70.75 | 150.0 | 470.0 | 690.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| retry_nokey_50 | 1000000 | 3435 | 3435 | 1701 | 996565 | 996565 | OK |
| retry_key_50 | 1000000 | 3192 | 3192 | 6320 | 996808 | 996808 | OK |

## Gửi lại cùng Idempotency-Key

`Key OK` = số request lần đầu thành công (mỗi request một key). Đúng khi số đơn trong DB bằng số key; cho phép dư tối đa bằng số user vì request đang chạy lúc Locust dừng vẫn có thể commit. Pha `nokey` là mốc trước cải tiến nên kỳ vọng ~2 đơn/key.

| Pha | Key OK | Đơn DB | Đơn dư | Đơn/key | Một đơn mỗi key |
|---|---:|---:|---:|---:|---|
| retry_nokey_50 | 1701 | 3435 | 1734 | 2.019 | KHÔNG |
| retry_key_50 | 3161 | 3192 | 31 | 1.01 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| retry_nokey_50 | 3425 | 764188 | 0 | 0 |
| retry_key_50 | 3123 | 583599 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 9709; tổng request thất bại: 1688.
- RPS từ pha đầu đến pha cuối có số liệu: 37.97 → 70.75; p95 trong khoảng 470.0–1100.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
