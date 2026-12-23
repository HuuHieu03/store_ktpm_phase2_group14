# Báo cáo Kiểm thử Hiệu năng & Chịu lỗi — `single-store-service`

Tài liệu tổng hợp toàn bộ kết quả đo đạc thực nghiệm qua các giai đoạn cải tiến kiến trúc Phase 2.

---

## Tổng quan nhanh các cải tiến (Key Metrics)

| Hạng mục cải tiến | Kịch bản & Môi trường | Trước (AS-IS) | Sau cải tiến | Minh chứng |
| :--- | :--- | :--- | :--- | :--- |
| **Caffeine v2 + BCrypt Bulkhead (`max=3`)** | `stress_500` *(Kaggle 4 vCPU, 1 BE)* | `207.04 RPS` · `p50 180 ms` · `p95` mua sắm `530–710 ms` | **`226.26 RPS`** · **`p50 6 ms`** · **`p95` mua sắm `27–77 ms`** · `0%` lỗi | [20261126T181318Z](results/20261126T181318Z/REPORT.md) |
| **Atomic Stock Update (`CONC-01`)** | `hotspot` 10–200 users *(Kaggle 4 vCPU, 1 BE)* | `FOR UPDATE` · `43.8–50.0` đơn/s · `0` deadlock | `42.7–48.5` đơn/s · **`0` deadlock** · toàn vẹn `OK` (`300/300`) | [20261122T104048Z](results/20261122T104048Z/REPORT.md) |
| **`Idempotency-Key` (`CONC-03`)** | `retry_50` *(Kaggle 4 vCPU, 1 BE)* | `100%` retry tạo đơn trùng · `42.79 RPS` | **`0` đơn trùng** (`1.007` đơn/key) · **`78.49 RPS`** · `p95` retry `160 ms` | [20261208T122041Z](results/20261208T122041Z/REPORT.md) |
| **Multi-Instance: Nginx + 2 BE + Redis** | Failover A/B khi tắt `api-1` *(Docker local)* | Downtime **`26.34s`** · lỗi **`34.09%`** | Downtime **`0.0s`** · lỗi **`0.0%`** · Redis **`hit_rate 99.92%`** | [20261213T143232Z](results/20261213T143232Z_multi_instance/REPORT.md) |

> **Lưu ý phạm vi so sánh:** Nhóm **Phần 1–3** đo trên **Kaggle CPU 4 vCPU (1 BE)** nên so sánh trực tiếp được trong từng kịch bản. **Phần 4** đo trên **Docker Desktop local** (workload đọc + failover/fallback, không có BCrypt `login`), nên **không so sánh RPS 1–1** với `stress_500` trên Kaggle.

---

## 1. Tải hỗn hợp (`stress` — Kaggle CPU 4 vCPU, 1 BE)

- **Workload:** `60%` danh sách SP, `15%` chi tiết SP, `10%` đăng nhập (BCrypt `cost=10`), `10%` đơn của tôi, `5%` tạo đơn; think time `1–3s`; 11 pha từ `5 → 500` users.
- **Điểm gãy AS-IS:** Ổn định ở `≤ 300` users (`p50 5–8 ms`), uốn cong ở `300–400` users, bão hòa ở `500` users (`~207 RPS`).

### 1.1. Tiến hóa qua 5 phiên bản

| Phiên bản (Commit) | `stress_400` (RPS · p50 · p95 · Lỗi) | `stress_500` (RPS · p50 · p95 · p99 · Lỗi) | Tổng reqs |
| :--- | :--- | :--- | ---: |
| **AS-IS** (`60864d7`) | 184.55 · 29 ms · 240 ms · 0.0% | 207.04 · 180 ms · 730 ms · 1.100 ms · 0.0% | 82.048 |
| **Caffeine v1** (`3a93a38`, `invalidateAll`) | 187.03 · 14 ms · 230 ms · 0.0% | 219.23 · 100 ms · 500 ms · 820 ms · 0.0% | 83.479 |
| **Caffeine v2** (`c152e56`, xóa đích danh) | 186.93 · 15 ms · 250 ms · 0.0% | 211.26 · 150 ms · 650 ms · 1.100 ms · 0.0% | 82.698 |
| **+ Bulkhead `max=2`** (`d48b83e`) | 174.88 · 6.0 ms · 1.900 ms · 0.88% | 218.37 · 7.0 ms · 2.000 ms · 2.100 ms · 2.24% | 82.019 |
| **+ Bulkhead `max=3`** (`88c1262`) | **189.80 · 4.0 ms · 190 ms · 0.0%** | **226.26 · 6.0 ms · 1.100 ms · 1.400 ms · 0.0%** | **84.160** |

### 1.2. Chi tiết từng Endpoint tại `stress_500` (AS-IS vs `88c1262`)

| Endpoint | Tỷ trọng | `p50` (AS-IS → Mới) | `p95` (AS-IS → Mới) | `p99` (AS-IS → Mới) |
| :--- | :---: | :---: | :---: | :---: |
| `GET /api/products` | 60% | 150 ms → **4 ms** (-97.3%) | 550 ms → **27 ms** (-95.1%) | 810 ms → **83 ms** (-89.8%) |
| `GET /api/products/{id}` | 15% | 150 ms → **4 ms** (-97.3%) | 530 ms → **29 ms** (-94.5%) | 740 ms → **84 ms** (-88.6%) |
| `GET /api/orders/me` | 10% | 210 ms → **21 ms** (-90.0%) | 710 ms → **64 ms** (-91.0%) | 900 ms → **99 ms** (-89.0%) |
| `POST /api/orders` | 5% | 210 ms → **34 ms** (-83.8%) | 650 ms → **77 ms** (-88.2%) | 840 ms → **120 ms** (-85.7%) |
| `POST /api/auth/login` | 10% | 570 ms → **1.100 ms** | 1.200 ms → **1.500 ms** | 1.500 ms → **1.600 ms** |
| **Toàn hệ thống** | **100%** | **180 ms → 6 ms (-96.7%)** | **730 ms → 1.100 ms** | **1.100 ms → 1.400 ms** |

- **Tài nguyên tại `stress_500` (`88c1262`):** CPU toàn máy **87.9% avg / 95.2% peak**; Java API **290.3%**, Locust **38.7%**, MySQL chỉ **15.4%** (`0` deadlock, `0` lock wait).
- **Kết luận:** Bulkhead `max=3` giữ nguyên `BCrypt cost=10` và bảo vệ trọn vẹn 90% luồng mua sắm (`p95` chỉ `27–77 ms`); HikariCP mặc định (`10`) không phải nút thắt trên 4 vCPU.

*(Baseline Pha 1 `5–60` users: [20261021T023505Z](results/20261021T023505Z/REPORT.md) — 13.943 reqs, 0 lỗi, đỉnh 29.27 RPS ở 60 users. Chi tiết 11 pha AS-IS: [20261116T145327Z](results/20261116T145327Z/REPORT.md).)*

### 1.3. Bản cuối (`20b19d7`) và baseline đo lại, 23/12

Baseline đo lại ở `98a9ba9` (cùng mã ứng dụng với `60864d7`). **Hai lượt rơi vào hai máy Kaggle nhanh chậm khác nhau**: khi chưa có tải, một lần đăng nhập mất 100–110 ms trên máy đo baseline và 140 ms trên máy đo bản cuối. Bảng này vì vậy bất lợi cho bản cuối.

| p95 (ms) | 300 user: baseline → cuối | 400 user: baseline → cuối | 500 user: baseline → cuối |
| :--- | ---: | ---: | ---: |
| `GET /api/products` | 56 → **20** | 190 → **56** | 640 → **51** |
| `GET /api/orders/me` | 93 → **33** | 250 → **69** | 790 → **60** |
| `POST /api/orders` | 140 → **110** | 230 → **150** | 710 → **130** |
| `POST /api/auth/login` | 360 → 440 | 630 → **2.100** | 1.300 → **2.200** |
| Lỗi | 0 → 0% | 0 → 0,39% | 0 → 2,09% |

- **Sức chứa theo ngưỡng M1 và M2: 300 user ở cả hai bản.** Từ 400 user, đăng nhập vượt 500 ms ở cả hai.
- Mọi lỗi của bản cuối là đăng nhập trả 503 do giới hạn băm mật khẩu. Xem sản phẩm và đặt hàng không lỗi.

### 1.4. Quá tải và chạy lâu (bản cuối, 23/12)

| Pha | Thành công | p95 danh sách | p95 đặt hàng | p95 đăng nhập |
| :--- | ---: | ---: | ---: | ---: |
| 300 user, vừa khởi động | 100% | 58 ms | 160 ms | 690 ms |
| 600 user | 97,81% | 86 ms | 180 ms | 2.200 ms |
| 1.000 user | 94,67% | 370 ms | 460 ms | 2.400 ms |
| Hạ về 300 user | 100% | 13 ms | 77 ms | 270 ms |
| 300 user trong 30 phút | 100% (267.287 request) | 6 ms | 45 ms | 150 ms |

- Hệ thống không sập ở 1.000 user và tự trở lại bình thường khi hạ tải. Lỗi chỉ ở đăng nhập.
- Trong 30 phút, p95 chung giữ ở 90–97 ms và bộ nhớ backend giữ ở khoảng 657 MB.
- Chi phí giám sát ở 200 user: CPU backend tăng 6,9–7,5 điểm % (100 là một luồng), ngưỡng 5; trước khi rút gọn là 12–32. p95 không đổi.

### 1.5. Từng cải tiến trong cùng một session (23/12)

Kịch bản `milestones` chạy 11 phiên bản trên cùng một máy, mỗi bản có database và Redis trống. Ô ghi **lượt A / B / C**. Lượt A chạy từ bản cuối về baseline; lượt B và C chạy chiều xuôi, trên máy chậm hơn. Chỉ so các dòng trong cùng một lượt; chênh dưới 10% coi như không đổi.

| Mốc | Thêm gì | p95 danh sách, 400 user | p95 đặt hàng, 400 | p95 đăng nhập, 400 | p95 danh sách, 500 | p95 đặt hàng, 500 | SQL/request | Đơn/s, 50 người mua một SKU | Trang đơn admin, p50 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | Code Phase 1 | 370 / 750 / 660 | 430 / 970 / 770 | 870 / 1400 / 1300 | 570 / 880 / 830 | 640 / 960 / 920 | 3,14 / 3,2 / 3,17 | 78,6 / 33,5 / 35,4 | 25 / 42,7 / 37 |
| cache1 | Cache sản phẩm | 200 / – / 560 | 270 / – / 720 | 740 / – / 1300 | 360 / – / 620 | 460 / – / 750 | 1,49 / – / 1,43 | 77,3 / – / 36,5 | 25 / – / 35,1 |
| atomic | Trừ kho một câu UPDATE | 190 / 400 / 360 | 250 / 550 / 480 | 650 / 1000 / 980 | 380 / 470 / 800 | 440 / 560 / 970 | 1,57 / 1,57 / 1,51 | 74,7 / 37,3 / 35,6 | 24,6 / 41 / 34,6 |
| cache2 | Xóa đúng cache vừa đổi | 140 / 390 / 1300 | 210 / 560 / 1500 | 630 / 1000 / 2300 | 410 / 520 / 750 | 480 / 680 / 1100 | 1,06 / 1,14 / 1,1 | 80,2 / 36,7 / 34,2 | 24,8 / 36 / 38,4 |
| bulkhead | Giới hạn băm mật khẩu | 45 / 100 / 100 | 100 / 230 / 190 | 730 / 2100 / 2100 | 40 / 120 / 76 | 80 / 240 / 130 | 1,13 / 1,11 / 1,12 | 76,7 / 37,6 / 44 | 25,2 / 34,2 / 35,1 |
| idempotency | Chống trùng đơn | 56 / 130 / 130 | 140 / 250 / 260 | 1000 / 2200 / 2100 | 40 / 100 / 75 | 84 / 180 / 140 | 1,18 / 1,2 / 1,23 | 72 / 41 / 42,9 | 25,7 / 34,8 / 32,8 |
| redis | Redis dùng chung | 63 / 180 / 130 | 140 / 300 / 210 | 1800 / 2300 / 2100 | 60 / 100 / 100 | 120 / 170 / 170 | 1,28 / 1,24 / 1,18 | 73,2 / 43,7 / 42,4 | 24,6 / 36,4 / 35,7 |
| search | Tối ưu tìm đơn | 56 / 160 / 140 | 110 / 280 / 230 | 1000 / 2100 / 2200 | 45 / 120 / 76 | 89 / 210 / 150 | 1,18 / 1,18 / 1,19 | 74,4 / 37,3 / 42,4 | 5,2 / 8,4 / 8,2 |
| observability | Giám sát, Flash Sale | 68 / 180 / 170 | 150 / 290 / 260 | 1400 / 2200 / 2200 | 50 / 100 / 87 | 100 / 190 / 160 | 1,25 / 1,24 / 1,22 | 61,9 / 37,5 / 39 | 5,5 / 9,4 / 9,6 |
| limits | Giới hạn mua, tính giá | 78 / 240 / 140 | 160 / 340 / 230 | 2000 / 2200 / 2200 | 45 / 200 / 100 | 95 / 340 / 160 | 1,31 / 1,28 / 1,29 | 57,2 / 38,6 / 41,7 | 5,7 / 9,2 / 8,5 |
| final | Cache Flash Sale, rút gọn số đo | 66 / 220 / 150 | 140 / 360 / 250 | 2000 / 2300 / 2200 | 41 / 110 / 100 | 100 / 190 / 180 | 1,3 / 1,27 / 1,26 | 56,6 / 39,8 / 44 | 5,8 / 8,9 / 8,5 |

- **Giới hạn băm mật khẩu** giúp nhiều nhất: ở 500 user, p95 đặt hàng giảm 83% / 65% / 88%. Đổi lại, p95 đăng nhập tăng 1,4–2,1 lần.
- **Cache sản phẩm** giảm 53–55% số câu SQL mỗi request; chỉ xóa cache của sản phẩm vừa đổi giảm thêm 27–32%.
- **Chống trùng đơn** làm p95 đặt hàng ở 400 user tăng 20–70 ms.
- **Tối ưu tìm đơn:** trang đơn của admin từ 22 xuống 3 câu SQL, nhanh hơn 4–5 lần.
- **Mua dồn một SKU, baseline → cuối: -28% / +19% / +24%.** Giảm ở máy nhanh, tăng ở hai máy chậm, nên kết quả tùy máy. Chưa kiểm chứng nguyên nhân.
- **Khởi động** lâu hơn baseline 3–5 giây.
- Hai số lạ chưa rõ nguyên nhân: `cache1` hết kết nối database hơn 30 giây ở lượt B, không lặp lại ở A và C; `cache2` ở 400 user chậm bất thường ở lượt C dù không có lỗi.
- Kho không lệch ở mọi mốc đã đo xong.

---

## 2. Tranh chấp 1 SKU nóng (`hotspot` / `CONC-01` — Kaggle CPU 4 vCPU)

- **Workload:** 100% user cùng đặt **1 SKU**, không think time (`10/50/100/200` users + `oversell_100` tồn đầu `300`).

| Pha | Trước: `FOR UPDATE` (`462fecf`) | Bị bác (`58af98f` — ghi đơn trước) | Sau: Atomic UPDATE (`a75256d`) |
| :--- | :--- | :--- | :--- |
| `hotspot_10` | 43.8 đơn/s · p95 290 ms | 21.0 đơn/s · 82% lỗi 409 | 42.7 đơn/s · p95 290 ms |
| `hotspot_50` | 48.4 đơn/s · p95 1.100 ms | 24.8 đơn/s · 88% lỗi 409 | 43.1 đơn/s · p95 1.400 ms |
| `hotspot_100` | 49.5 đơn/s · p95 2.300 ms | 26.2 đơn/s · 88% lỗi 409 | 46.9 đơn/s · p95 2.300 ms |
| `hotspot_200` | 50.0 đơn/s · p95 4.300 ms | 24.5 đơn/s · 88% lỗi 409 | 48.5 đơn/s · p95 4.500 ms |
| **Deadlock / Oversell** | **0** · OK (300/300) | **50.599** · OK (300/300) | **0** · OK (300/300) |

- **Kết luận:** Atomic Update không tăng trần ~48 đơn/s của 1 dòng nóng (giới hạn bởi khóa dòng + `fsync` mỗi lần commit ~21 ms/đơn), nhưng đảm bảo **0 deadlock, 0 oversell** và bỏ được thao tác đọc–sửa–ghi trên entity. Chi tiết: [ADR CONC-01](../worklogs/2026-11-22_sonha_db_adr-atomic-stock-update.md).

- **Bản cuối `20b19d7`, 23/12:** 28,9 / 32,5 / 35,3 đơn/s ở 10 / 50 / 100 user; ở 200 user, 42,8% trả 503 vì có giới hạn số đơn xử lý cùng lúc. 0 deadlock, bán đúng 300/300. **Chưa đạt ngưỡng 45 đơn/s.** Máy đo khác với bảng trên, nên chênh lệch không quy hết cho code.

---

## 3. Chống tạo trùng đơn (`retry` / `CONC-03` — Kaggle CPU 4 vCPU)

- **Workload:** `50` users mua 1 SKU trong `90s`, mỗi đơn gửi lại lần 2 để giả lập client timeout (commit `9285df2`).

| Pha | Gửi đầu OK | Đơn DB | Đơn/key | Lỗi / Trùng đơn | RPS | `p95` gửi đầu / gửi lại | Kho & Deadlock |
| :--- | ---: | ---: | ---: | :---: | ---: | :---: | :---: |
| `retry_nokey_50` | 1.918 | 3.862 | `2.014` | **1.903 (49.8%)** | 42.79 | 810 / 810 ms | OK · 0 |
| **`retry_key_50`** | **3.507** | **3.532** | **`1.007`** | **0 (0.0%)** | **78.49** | **320 / 160 ms** | **OK · 0** |

- **Kết luận:** Có `Idempotency-Key` loại bỏ hoàn toàn đơn trùng; lần gửi lại chỉ đọc bảng `idempotency_keys` (`p50 9 ms`), không chiếm khóa dòng SKU nóng. Chi tiết: [ADR CONC-03](../worklogs/2026-12-08_sonha_db_adr-idempotency-key.md).

- **Bản cuối `20b19d7`, 23/12:** không khóa 1.701 lần mua ra 3.435 đơn; có khóa 3.161 lần mua ra 3.192 đơn, **0 đơn trùng** (31 đơn chênh là đơn đang xử lý lúc dừng đo).

---

## 4. Kiến trúc Multi-Instance: Nginx + 2 BE + Redis (Docker Desktop local)

- **Hạ tầng:** `nginx:1.27` (`:18081`) → `api-1` & `api-2` → `redis:7-alpine` + `mysql:8.4`; script chạy tự động: [verify_multi_instance.py](verify_multi_instance.py).

### 4.1. Đối chứng A/B Failover & Recovery — Suite C (`60s`, `8 workers`, tắt `api-1` ở `t=15s`, bật lại `t=30s`)

| Chỉ số | Phiên A: 1 BE (`api-1`) | Phiên B: 2 BE + Redis |
| :--- | :---: | :---: |
| **Tổng requests / Lỗi (%)** | 308 / **105 (34.09%)** | **8.576 / 0 (0.0%)** |
| **Service Downtime (s)** | **26.34s** | **0.0s** |
| **`api-1` Recovery Time (s)** | 12.17s | 12.54s |
| **Pha 1 Normal (`p50 / p95`)** | 43.09 / 4.011 ms *(chạm upstream đã tắt)* | **16.63 / 39.11 ms** |
| **Pha 2 Outage (`p50 / p95 / max`, lỗi)** | 3.018 / 4.031 / 4.038 ms (**100%**) | **18.37 / 3.019 / 3.046 ms (0.0%)** |
| **Pha 3 Recovery (`p50 / p95`)** | 3.004 / 3.035 ms | **12.35 / 32.37 ms** |
| **Redis keys (trước → sau kill)** | 2 → 2 | **2 → 2** |

### 4.2. Tổng hợp các kịch bản con còn lại (Suite A, B, D, E)

| Suite | Kịch bản | Kết quả | Số liệu chính |
| :--- | :--- | :---: | :--- |
| **A** | Chia tải, Cache, Logout JWT, Rate Limit | **4/4 PASS** | `api-2: 11 / api-1: 9` · `leaked_tokens = 0` · Rate limit `20 qua / 5 trả 429` |
| **B** | Tải đọc song song (`20 workers`, `30s`) | **PASS** | **`856.38 RPS`** · `p50 21.43 ms` · `p95 38.39 ms` · `0%` lỗi · Redis `1.25 MiB` / `0 evicted` |
| **D** | Graceful Fallback khi **Redis tắt** | **PASS** | `health = 200`, `products = 30/30 (200)`, `login = 5/5 (401)` · `p50 15.29 ms → 524.12 ms` *(chờ timeout `500ms`)* |
| **E** | `TC-E1` **MySQL tắt** | *Cần tuning* | Timeout sau `10s` (không lộ SQL) do HikariCP `connection-timeout` mặc định `30s`; bật lại hồi phục sau **`6.85s`** |
| **E** | `TC-E2` **Restart cả 2 BE** *(Redis sống)* | *Cache giữ* | Redis keys **`4 → 3`** *(1 key `page` TTL `10s` tự hết hạn lúc 2 BE restart ~15s)* |

- **Sửa lỗi miss ảo `product:pages:gen` (Suite B):** Trước sửa `setIfAbsent("0")` → `19.532 misses` (`hit_rate = 56.13%`); sau sửa → **`35 misses` (`hit_rate = 99.92%`)**.

---

## 5. Điểm cần lưu ý & Hướng cải thiện tiếp theo

1. **(Đã làm 23/12)** **Giảm `proxy_connect_timeout` trong `docker/nginx.conf`:** Trước để `3s` nên `p95` Pha 2 (Suite C) chạm `3.019 ms` khi retry từ node chết sang node sống; giảm xuống `1s` sẽ cải thiện rõ độ trễ đuôi lúc failover.
2. **Giảm `spring.datasource.hikari.connection-timeout`:** Hiện mặc định `30s`; hạ xuống `3–5s` để API fail-fast trả `500 DATABASE_ERROR` sạch khi MySQL sập.
3. **Refresh Token & Observability:** Thêm Refresh Token để giảm tần suất chạy BCrypt thực tế; gắn Actuator/Prometheus để xuất metrics `hikaricp`, `Caffeine`/`Redis` và `Bulkhead` realtime.

---

## Phụ lục: Danh mục thư mục minh chứng (`performance/results/`)

| Run ID | Nội dung |
| :--- | :--- |
| [20261021T023505Z](results/20261021T023505Z/REPORT.md) | Baseline Pha 1 (`5–60` users, `941ec24`) |
| [20261116T145327Z](results/20261116T145327Z/REPORT.md) | Stress Ladder Pha 2 AS-IS (`5–500` users, `60864d7`) |
| [20261121T153809Z](results/20261121T153809Z/REPORT.md) | Hotspot trước CONC-01 (`FOR UPDATE`, `462fecf`) |
| [20261122T090451Z](results/20261122T090451Z/REPORT.md) | Hotspot CONC-01.3 bị bác (`58af98f`, deadlock) |
| [20261122T104048Z](results/20261122T104048Z/REPORT.md) | Hotspot CONC-01.5 sau cải tiến (Atomic Update, `a75256d`) |
| [20261126T181318Z](results/20261126T181318Z/REPORT.md) | Stress Ladder sau Caffeine v2 + Bulkhead `max=3` (`88c1262`) |
| [20261208T122041Z](results/20261208T122041Z/REPORT.md) | Kịch bản `retry` — `Idempotency-Key` (`9285df2`) |
| [20261213T055600Z_multi_instance](results/20261213T055600Z_multi_instance/REPORT.md) | Multi-Instance lượt 1 (trước sửa `product:pages:gen`) |
| [20261213T061255Z_multi_instance](results/20261213T061255Z_multi_instance/REPORT.md) | Multi-Instance lượt 2 (sau sửa `product:pages:gen`, `hit_rate 99.92%`) |
| [20261213T143232Z_multi_instance](results/20261213T143232Z_multi_instance/REPORT.md) | Multi-Instance Suite C (A/B Failover), Suite D (Fallback Latency), Suite E |
| [20261223T131106Z_stress_baseline](results/20261223T131106Z_stress_baseline/REPORT.md) | Stress baseline đo lại (`98a9ba9`) |
| [20261223T131104Z_stress](results/20261223T131104Z_stress/REPORT.md) | Stress bản cuối (`20b19d7`) |
| [20261223T140041Z_stress_1000](results/20261223T140041Z_stress_1000/REPORT.md) | 300–1.000 user rồi về 300, bản cuối |
| [20261223T140959Z_soak](results/20261223T140959Z_soak/REPORT.md) | 300 user trong 30 phút, bản cuối |
| [20261223T131108Z_hotspot](results/20261223T131108Z_hotspot/REPORT.md) | Hotspot bản cuối |
| [20261223T140039Z_retry](results/20261223T140039Z_retry/REPORT.md) | Gửi lại đơn, bản cuối |
| [20261223T140043Z_obs](results/20261223T140043Z_obs/REPORT.md) | Chi phí giám sát, bản cuối |
| [20261223T131054Z_milestones_reverse](results/20261223T131054Z_milestones_reverse/MILESTONES.md) | 11 mốc, lượt A |
| [20261223T131053Z_milestones](results/20261223T131053Z_milestones/MILESTONES.md) | 11 mốc, lượt B |
| [20261223T141131Z_milestones_3](results/20261223T141131Z_milestones_3/MILESTONES.md) | 11 mốc, lượt C |
