# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `db_timeouts`
- Thời điểm UTC: 2026-12-22T15:52:33.131610+00:00
- Git commit: `951a3488f214c06bbce67ac21da7a4b354e80e18`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mix_before_1 | 200 | 60 | 5540 | 0 | 0.0 | 93.48 | 4.0 | 130.0 | 210.0 |
| mix_after_1 | 200 | 60 | 5506 | 0 | 0.0 | 92.87 | 5.0 | 120.0 | 220.0 |
| mix_after_2 | 200 | 60 | 5533 | 0 | 0.0 | 93.33 | 5.0 | 130.0 | 230.0 |
| mix_before_2 | 200 | 60 | 5489 | 0 | 0.0 | 92.59 | 5.0 | 130.0 | 230.0 |
| hot_before_1 | 100 | 60 | 2279 | 0 | 0.0 | 38.56 | 2400.0 | 2800.0 | 2800.0 |
| hot_after_1 | 100 | 60 | 2194 | 2 | 0.09 | 37.12 | 2500.0 | 2900.0 | 2900.0 |
| hot_after_2 | 100 | 60 | 2249 | 1 | 0.04 | 38.06 | 2400.0 | 2800.0 | 3000.0 |
| hot_before_2 | 100 | 60 | 2151 | 0 | 0.0 | 36.38 | 2600.0 | 2900.0 | 3000.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| hot_before_1 | 1000000 | 2404 | 2404 | 2279 | 997596 | 997596 | OK |
| hot_after_1 | 1000000 | 2316 | 2316 | 2192 | 997684 | 997684 | OK |
| hot_after_2 | 1000000 | 2372 | 2372 | 2248 | 997628 | 997628 | OK |
| hot_before_2 | 1000000 | 2270 | 2270 | 2151 | 997730 | 997730 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| mix_before_1 | 0 | 0 | 0 | 0 |
| mix_after_1 | 0 | 0 | 0 | 0 |
| mix_after_2 | 0 | 0 | 0 | 0 |
| mix_before_2 | 0 | 0 | 0 | 0 |
| hot_before_1 | 2403 | 538285 | 0 | 0 |
| hot_after_1 | 2315 | 539629 | 0 | 0 |
| hot_after_2 | 2371 | 538546 | 0 | 0 |
| hot_before_2 | 2269 | 538868 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 30941; tổng request thất bại: 3.
- RPS từ pha đầu đến pha cuối có số liệu: 93.48 → 36.38; p95 trong khoảng 120.0–2900.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.

## Trước và sau khi giới hạn thời gian chờ MySQL (INFRA-01)

Trước: chờ kết nối 30 s, không giới hạn mở kết nối và chờ trả lời, hạn ghi đơn 10 s. Sau: 3 s, 2 s, 10 s, 5 s.

| Pha | Request | p95 (ms) | 503 | Lỗi khác | Chờ kết nối quá hạn | Đơn/giây | Kho đúng |
|---|---:|---:|---:|---:|---:|---:|---|
| `mix_before_1` | 5540 | 130 | 0 | 0 | 0.0 | - | - |
| `mix_after_1` | 5506 | 120 | 0 | 0 | 0.0 | - | - |
| `mix_after_2` | 5533 | 130 | 0 | 0 | 0.0 | - | - |
| `mix_before_2` | 5489 | 130 | 0 | 0 | 0.0 | - | - |
| `hot_before_1` | 2279 | 2800 | 0 | 0 | 0.0 | 40.1 | có |
| `hot_after_1` | 2194 | 2900 | 2 | 0 | 2.0 | 38.6 | có |
| `hot_after_2` | 2249 | 2800 | 1 | 0 | 1.0 | 39.5 | có |
| `hot_before_2` | 2151 | 2900 | 0 | 0 | 0.0 | 37.8 | có |

AC-6 (tải hỗn hợp): p95 trung bình đổi -3.8% (cho phép +10%), 0 lỗi, chờ kết nối quá hạn [0.0, 0.0]: **ĐẠT**.

AC-7 (100 khách mua một SKU): đơn/giây trung bình đổi +0.3% (cho phép -10%), chỉ có 503 và kho đúng: có: **ĐẠT**.
