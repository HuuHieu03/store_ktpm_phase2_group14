# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `stress_1000`
- Thời điểm UTC: 2026-12-23T14:03:46.385375+00:00
- Git commit: `20b19d7671fc95515c519fbb8cd051cf65c48aef`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.
- Kịch bản stress_1000: cùng workload 60/15/10/10/5 và think time 1–3 s như stress, 300 đến 1000 user để tìm điểm gãy. Có mức lỗi từ 40% thì bỏ các mức còn lại.
- Pha `recover_300` chạy sau mức cao nhất trên cùng tiến trình API: so với `stress_300` để biết hệ thống có tự trở lại bình thường sau quá tải không.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| smoke | 5 | 60 | 150 | 0 | 0.0 | 2.54 | 7.0 | 130.0 | 170.0 |
| stress_300 | 300 | 90 | 12493 | 0 | 0.0 | 140.29 | 9.0 | 190.0 | 540.0 |
| stress_400 | 400 | 90 | 16189 | 42 | 0.26 | 181.07 | 15.0 | 660.0 | 2000.0 |
| stress_450 | 450 | 90 | 17702 | 104 | 0.59 | 198.24 | 13.0 | 1500.0 | 2100.0 |
| stress_500 | 500 | 90 | 19319 | 259 | 1.34 | 216.19 | 17.0 | 2000.0 | 2200.0 |
| stress_600 | 600 | 90 | 23065 | 504 | 2.19 | 258.47 | 16.0 | 2100.0 | 2200.0 |
| stress_700 | 700 | 90 | 26732 | 891 | 3.33 | 297.42 | 26.0 | 2100.0 | 2200.0 |
| stress_800 | 800 | 90 | 30473 | 1350 | 4.43 | 340.15 | 30.0 | 2100.0 | 2200.0 |
| stress_900 | 900 | 90 | 34064 | 1640 | 4.81 | 376.97 | 62.0 | 2100.0 | 2200.0 |
| stress_1000 | 1000 | 90 | 36137 | 1925 | 5.33 | 402.87 | 130.0 | 2200.0 | 2400.0 |
| recover_300 | 300 | 90 | 12726 | 0 | 0.0 | 142.23 | 4.0 | 140.0 | 240.0 |

## Sức chứa theo ngưỡng đề xuất

Đạt khi availability (% request thành công) ≥ 99% và p95 từng API không vượt ngưỡng ở dòng đầu. Ngưỡng là đề xuất, nhóm chưa chốt. CPU máy gồm cả API, MySQL và Locust; CPU Locust gần 100% (một lõi) thì máy phát tải là chỗ nghẽn, không kết luận về hệ thống ở mức đó.

| Pha | Users | Availability % | `GET /api/products` | `GET /api/products/{id}` | `GET /api/orders/me` | `POST /api/orders` | `POST /api/auth/login` | CPU máy % | CPU Locust % | Đạt |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| ngưỡng | | 99 | 100 | 100 | 100 | 200 | 500 | | | |
| smoke | 5 | 100 | 15 | 44 | 54 | 330 | 170 | 4 | 1 | KHÔNG |
| stress_300 | 300 | 100 | 58 | 53 | 68 | 160 | 690 | 82 | 33 | KHÔNG |
| stress_400 | 400 | 99.74 | 88 | 82 | 110 | 230 | 2100 | 95 | 46 | KHÔNG |
| stress_450 | 450 | 99.41 | 70 | 72 | 86 | 200 | 2200 | 95 | 49 | KHÔNG |
| stress_500 | 500 | 98.66 | 100 | 89 | 120 | 210 | 2200 | 96 | 52 | KHÔNG |
| stress_600 | 600 | 97.81 | 86 | 99 | 110 | 180 | 2200 | 97 | 55 | KHÔNG |
| stress_700 | 700 | 96.67 | 160 | 150 | 180 | 250 | 2200 | 98 | 62 | KHÔNG |
| stress_800 | 800 | 95.57 | 120 | 130 | 150 | 200 | 2200 | 99 | 66 | KHÔNG |
| stress_900 | 900 | 95.19 | 210 | 220 | 250 | 300 | 2300 | 99 | 71 | KHÔNG |
| stress_1000 | 1000 | 94.67 | 370 | 370 | 430 | 460 | 2400 | 99 | 75 | KHÔNG |
| recover_300 | 300 | 100 | 13 | 13 | 30 | 77 | 270 | 66 | 32 | Đạt |

Mức cao nhất mà nó và mọi mức thấp hơn đều đạt: **không có**.

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| smoke | 0 | 0 | 0 | 0 |
| stress_300 | 0 | 0 | 0 | 0 |
| stress_400 | 0 | 0 | 0 | 0 |
| stress_450 | 0 | 0 | 0 | 0 |
| stress_500 | 0 | 0 | 0 | 0 |
| stress_600 | 0 | 0 | 0 | 0 |
| stress_700 | 0 | 0 | 0 | 0 |
| stress_800 | 0 | 0 | 0 | 0 |
| stress_900 | 0 | 0 | 0 | 0 |
| stress_1000 | 0 | 0 | 0 | 0 |
| recover_300 | 0 | 0 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 229050; tổng request thất bại: 6715.
- RPS từ pha đầu đến pha cuối có số liệu: 2.54 → 142.23; p95 trong khoảng 130.0–2200.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.
