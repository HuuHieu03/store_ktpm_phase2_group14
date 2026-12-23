# Báo cáo kiểm thử tải Single Store Team

- Kịch bản: `db_wait`
- Thời điểm UTC: 2026-12-22T14:12:50.348598+00:00
- Git commit: `40b3d54daac84978e87b7295fc69578e5dcfe6eb`
- Nơi chạy: Kaggle CPU Notebook
- CPU: 4 luồng; RAM: 31.35 GiB
- Java: openjdk version "21.0.13.1" 2026-11-17
- MySQL: 8.0.46-0ubuntu0.24.04.6
- Locust: locust 2.32.1 from /usr/local/lib/python3.13/dist-packages/locust (Python 3.13.18)
- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.

| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dbwait_30000_100_1 | 100 | 60 | 1869 | 0 | 0.0 | 31.62 | 3000.0 | 3400.0 | 3500.0 |
| dbwait_3000_100_1 | 100 | 60 | 1744 | 91 | 5.22 | 29.51 | 3200.0 | 3400.0 | 3500.0 |
| dbwait_5000_100_1 | 100 | 60 | 1679 | 0 | 0.0 | 28.4 | 3200.0 | 4200.0 | 4300.0 |
| dbwait_5000_100_2 | 100 | 60 | 1713 | 0 | 0.0 | 28.98 | 3200.0 | 3700.0 | 3700.0 |
| dbwait_3000_100_2 | 100 | 60 | 1839 | 27 | 1.47 | 31.12 | 3100.0 | 3300.0 | 3400.0 |
| dbwait_30000_100_2 | 100 | 60 | 1869 | 0 | 0.0 | 31.62 | 2900.0 | 3300.0 | 3500.0 |
| dbwait_30000_200_1 | 200 | 60 | 1595 | 0 | 0.0 | 26.97 | 7000.0 | 8300.0 | 8400.0 |
| dbwait_3000_200_1 | 200 | 60 | 3422 | 1825 | 53.33 | 57.9 | 3000.0 | 3400.0 | 3500.0 |
| dbwait_5000_200_1 | 200 | 60 | 2098 | 308 | 14.68 | 35.47 | 5200.0 | 5400.0 | 5500.0 |

## Toàn vẹn tồn kho SKU nóng

Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.

| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |
|---|---:|---:|---:|---:|---:|---:|---|
| dbwait_30000_100_1 | 1000000 | 1985 | 1985 | 1869 | 998015 | 998015 | OK |
| dbwait_3000_100_1 | 1000000 | 1770 | 1770 | 1653 | 998230 | 998230 | OK |
| dbwait_5000_100_1 | 1000000 | 1792 | 1792 | 1679 | 998208 | 998208 | OK |
| dbwait_5000_100_2 | 1000000 | 1833 | 1833 | 1713 | 998167 | 998167 | OK |
| dbwait_3000_100_2 | 1000000 | 1930 | 1930 | 1812 | 998070 | 998070 | OK |
| dbwait_30000_100_2 | 1000000 | 1988 | 1988 | 1869 | 998012 | 998012 | OK |
| dbwait_30000_200_1 | 1000000 | 1811 | 1811 | 1595 | 998189 | 998189 | OK |
| dbwait_3000_200_1 | 1000000 | 1719 | 1719 | 1597 | 998281 | 998281 | OK |
| dbwait_5000_200_1 | 1000000 | 1971 | 1971 | 1790 | 998029 | 998029 | OK |

## Tranh chấp khoá InnoDB (chênh lệch trong pha)

| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |
|---|---:|---:|---:|---:|
| dbwait_30000_100_1 | 1984 | 545924 | 0 | 0 |
| dbwait_3000_100_1 | 1769 | 547345 | 0 | 0 |
| dbwait_5000_100_1 | 1791 | 547151 | 0 | 0 |
| dbwait_5000_100_2 | 1832 | 543931 | 0 | 0 |
| dbwait_3000_100_2 | 1929 | 540285 | 0 | 0 |
| dbwait_30000_100_2 | 1987 | 549644 | 0 | 0 |
| dbwait_30000_200_1 | 1810 | 575024 | 0 | 0 |
| dbwait_3000_200_1 | 1718 | 545632 | 0 | 0 |
| dbwait_5000_200_1 | 1970 | 560211 | 0 | 0 |

## Đối chiếu tự động

- Tổng request trong các pha có CSV: 17828; tổng request thất bại: 2251.
- RPS từ pha đầu đến pha cuối có số liệu: 31.62 → 35.47; p95 trong khoảng 3300.0–8300.0 ms.
- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.
- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; đây là giới hạn của phép so sánh giữa các pha.
- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.

## Tệp minh chứng

`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, `*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.

- Quét api.log: 0 dòng có mẫu ERROR/Exception. Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi.
- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.

## Chờ kết nối DB bao lâu thì báo lỗi (INFRA-01)

Mọi user mua chung 1 SKU, không nghỉ. 30000 ms là mặc định hiện tại.

| Pha | Chờ tối đa (ms) | User | Request | 503 | 503 (%) | Lỗi khác | Đơn/giây | Kho đúng |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `dbwait_30000_100_1` | 30000 | 100 | 1869 | 0 | 0.0 | 0 | 33.1 | có |
| `dbwait_3000_100_1` | 3000 | 100 | 1744 | 91 | 5.22 | 0 | 29.5 | có |
| `dbwait_5000_100_1` | 5000 | 100 | 1679 | 0 | 0.0 | 0 | 29.9 | có |
| `dbwait_5000_100_2` | 5000 | 100 | 1713 | 0 | 0.0 | 0 | 30.6 | có |
| `dbwait_3000_100_2` | 3000 | 100 | 1839 | 27 | 1.47 | 0 | 32.2 | có |
| `dbwait_30000_100_2` | 30000 | 100 | 1869 | 0 | 0.0 | 0 | 33.1 | có |
| `dbwait_30000_200_1` | 30000 | 200 | 1595 | 0 | 0.0 | 0 | 30.2 | có |
| `dbwait_3000_200_1` | 3000 | 200 | 3422 | 1825 | 53.33 | 0 | 28.6 | có |
| `dbwait_5000_200_1` | 5000 | 200 | 2098 | 308 | 14.68 | 0 | 32.9 | có |

100 user, trung bình các lượt: 3000 ms từ chối 3.34%, 5000 ms từ chối 0.00%.
Quy tắc chốt trước khi đo: chọn 3000 ms, trừ khi nó từ chối > 5% và 5000 ms từ chối < 1%. Kết quả: **3000 ms**.
