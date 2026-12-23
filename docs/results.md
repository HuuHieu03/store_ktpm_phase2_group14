# Kết quả trước và sau cải tiến

*Đối chiếu: `main` tại `4b8e01c`, 23/12/2026. Bản cuối được đo tải là `20b19d7`; sau đó code chỉ đổi cấu hình Nginx.*

Chỉ so hai số khi cùng môi trường và cùng kịch bản. Trạng thái có ba mức: *Đạt*, *Chưa đạt*, *Chưa đo*.

## 1. Tóm tắt theo chỉ số

Định nghĩa và ngưỡng nằm ở [yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md). Tải chuẩn là 300 user.
M2 và M3 lấy từ hai lượt đo ngày 23/12 ở [mục 2.1](#21-bản-cuối-2312).

| Mã | Chỉ số | Ngưỡng | Trước | Sau | Trạng thái |
|---|---|---:|---:|---:|---|
| M1 | Request thành công ở tải chuẩn | ≥ 99% | 100% | 100% | Đạt |
| M1 | Request thành công khi mất 1 backend | ≥ 99% | 65,9% | 100% | Đạt |
| M2 | p95 xem sản phẩm | ≤ 100 ms | 56 ms | 20 ms | Đạt |
| M2 | p95 xem đơn của tôi | ≤ 100 ms | 93 ms | 33 ms | Đạt |
| M2 | p95 đặt hàng | ≤ 200 ms | 140 ms | 110 ms | Đạt |
| M2 | p95 đăng nhập | ≤ 500 ms | 360 ms | 440 ms | Đạt, nhưng chậm hơn trước |
| M3 | Số user tối đa còn đạt M1 và M2 | ≥ 300 | 300 | 300 | Đạt, không tăng |
| M4 | Đơn/giây trên một SKU nóng | ≥ 45 | 49,5 | 35,3 | **Chưa đạt** |
| M5 | Bán vượt tồn, đơn trùng | 0 | 1.903 đơn trùng | 0 | Đạt |
| M6 | Phát hiện sự cố | ≤ 30 giây | Không có cảnh báo | 9–15 giây | Đạt |
| M6 | Backend chết chạy lại được | ≤ 30 giây | 12,2 giây | 35–45 giây (13/12: 12,5) | **Chưa đạt** |
| M6 | Chuyển sang replica | ≤ 30 giây | Không có replica | 75,5 giây (15/12: 26) | **Chưa đạt** |
| M7 | Bài kiểm bảo mật không đạt | 0, trừ 2 bài đã chấp nhận | – | 2 bài đã chấp nhận | Đạt |

- **M2:** ngay sau khi khởi động, p95 đăng nhập lên tới 690 ms; chạy nóng rồi mới xuống dưới 500 ms.
- **M4:** hai số đo trên hai máy Kaggle khác nhau, nên chưa kết luận được là code làm chậm đi. Xem [mục 3](#3-một-sku-nóng).
- **M6:** số 23/12 đo trên máy cá nhân, Docker chỉ có 3 GB RAM. Xem [mục 5](#5-chịu-lỗi-và-phục-hồi).

## 2. Tải hỗn hợp

Kaggle CPU 4 luồng, 1 backend, không Redis, MySQL cùng máy. Mỗi user nghỉ 1–3 giây giữa hai thao tác.
Tỉ lệ: 60% danh sách sản phẩm, 15% chi tiết, 10% đăng nhập, 10% đơn của tôi, 5% đặt hàng.

| Lượt đo | Commit | Đã có gì |
|---|---|---|
| [16/11](../performance/results/20261116T145327Z/REPORT.md) | `60864d7` | Chưa cải tiến |
| [26/11](../performance/results/20261126T181318Z/REPORT.md) | `88c1262` | Cache, bulkhead, trừ kho nguyên tử |
| [10/12](../performance/results/20261210T032612Z/REPORT.md) | `68f47bc` | Thêm chống trùng đơn, tối ưu tìm đơn |

### 2.1. Bản cuối, 23/12

[Baseline đo lại](../performance/results/20261223T131106Z_stress_baseline/REPORT.md) (`98a9ba9`, cùng mã ứng dụng với `60864d7`) so với
[bản cuối](../performance/results/20261223T131104Z_stress/REPORT.md) (`20b19d7`). **p95 (ms):**

| API | 300 user | 400 user | 500 user |
|---|---|---|---|
| Danh sách sản phẩm | 56 → 20 | 190 → 56 | 640 → 51 |
| Đơn của tôi | 93 → 33 | 250 → 69 | 790 → 60 |
| Đặt hàng | 140 → 110 | 230 → 150 | 710 → 130 |
| Đăng nhập | 360 → **440** | 630 → **2.100** | 1.300 → **2.200** |
| Lỗi | 0 → 0% | 0 → 0,39% | 0 → 2,09% |

- Hai lượt rơi vào hai máy Kaggle khác nhau; máy đo bản cuối chậm hơn, nên bảng này bất lợi cho bản cuối.
- Mọi lỗi của bản cuối là đăng nhập trả 503, do giới hạn số lượt băm mật khẩu cùng lúc. Xem sản phẩm và đặt hàng không lỗi.
- Từ 400 user, đăng nhập vượt 500 ms ở **cả hai** bản, nên sức chứa vẫn là 300 user.

**Quá tải và chạy lâu, bản cuối:**

| Bài đo | Kết quả | Trạng thái |
|---|---|---|
| [Tăng tới 1.000 user](../performance/results/20261223T140041Z_stress_1000/REPORT.md) rồi về 300 (NFR-16) | Ở 1.000 user: 94,67% thành công, không sập. Về 300 user: 100%, không phải khởi động lại | Đạt |
| [300 user trong 30 phút](../performance/results/20261223T140959Z_soak/REPORT.md) (NFR-17) | 267.287 request, 0 lỗi; p95 chung giữ ở 90–97 ms, bộ nhớ khoảng 657 MB | Đạt |

Tác dụng của từng cải tiến, đo 11 phiên bản trên cùng một máy: [REPORT.md, mục 1.5](../performance/REPORT.md).

### 2.2. Các lượt trong quá trình làm

**p95 (ms): 16/11 → 26/11 → 10/12**

| API | 300 user | 400 user | 500 user |
|---|---|---|---|
| Danh sách sản phẩm | 42 → 7 → 8 | 150 → 14 → 12 | 550 → 27 → 20 |
| Chi tiết sản phẩm | 44 → 7 → 7 | 140 → 13 → 14 | 530 → 29 → 17 |
| Đơn của tôi | 78 → 27 → 15 | 180 → 42 → 24 | 710 → 64 → 34 |
| Đặt hàng | 98 → 41 → 47 | 190 → 55 → 60 | 650 → 77 → 78 |
| Đăng nhập | 300 → 210 → 240 | 540 → 500 → 410 | 1.200 → 1.500 → **1.900** |
| Tất cả | 140 → 120 → 120 | 240 → 190 → 160 | 730 → **1.100** → **960** |
| Request/giây | 142,1 → 142,9 → 143,5 | 184,6 → 189,8 → 190,0 | 207,0 → 226,3 → 226,6 |

**Đọc bảng này:**

- Mua sắm nhanh hơn nhiều và gần như không chậm đi khi tăng từ 300 lên 500 user.
- Đăng nhập ở 500 user **chậm hơn trước**, và 11/2.012 lượt bị lỗi ở lượt 10/12. Đây là cái giá của việc giới hạn 3 lượt BCrypt.
  Vì đăng nhập chiếm 10% request, nó kéo p95 của dòng "Tất cả" lên.
- Request/giây tăng ít vì mỗi user đều nghỉ 1–3 giây; chỉ số này không đo được sức chứa tối đa.

## 3. Một SKU nóng

Kaggle, mọi user cùng mua một sản phẩm và không nghỉ.

| Số user | [Trước](../performance/results/20261121T153809Z/REPORT.md) `462fecf` | [Phương án bị loại](../performance/results/20261122T090451Z/REPORT.md) `58af98f` | [Sau](../performance/results/20261122T104048Z/REPORT.md) `a75256d` |
|---:|---:|---:|---:|
| 10 | 43,8 đơn/giây | 21,0 | 42,7 |
| 50 | 48,4 | 24,8 | 43,1 |
| 100 | 49,5 | 26,2 | 46,9 |
| 200 | 50,0 | 24,5 | 48,5 |
| Bán vượt (tồn 300) | 0 | 0 | 0 |
| Deadlock | 0 | 50.599 | 0 |

**Bản cuối** ([23/12](../performance/results/20261223T131108Z_hotspot/REPORT.md), `20b19d7`): 28,9 / 32,5 / 35,3 đơn/giây ở 10 / 50 / 100 user.
Ở 200 user, 42,8% đơn bị trả 503 vì có giới hạn số đơn xử lý cùng lúc. Bán đúng 300/300, 0 deadlock.
So 11 phiên bản, mỗi lượt trên một máy: một lượt giảm 28%, hai lượt tăng 19% và 24%. Kết quả tùy máy, nên **chưa kết luận** được code làm nhanh hay chậm đi.

Trừ kho nguyên tử **không làm nhanh hơn**. [Lượt 22/12](../performance/results/20261222T155016Z_db_timeouts_load/REPORT.md) đo được
37,8–40,1 đơn/giây ở 100 user bằng kịch bản `db_timeouts`; bản trước và sau của chính lượt đó gần như bằng nhau
(trung bình 38,95 và 39,05).

## 4. Tính đúng của dữ liệu

| Bài kiểm | Trước | Sau | Môi trường |
|---|---|---|---|
| Gửi lại đơn sau timeout | 1.903/1.903 lần tạo đơn trùng | 0/3.505 | [Kaggle, 08/12](../performance/results/20261208T122041Z/REPORT.md); [đo lại bản cuối](../performance/results/20261223T140039Z_retry/REPORT.md): 0 đơn trùng |
| 2 request cùng thêm một món vào giỏ | 199/200 lượt có lỗi 409 | 0/200 | Docker, MySQL, 21/12 |
| Hủy đơn hai lần cùng lúc | Có thể hoàn kho hai lần | Hoàn một lần | 2 backend, H2 |
| 300 đơn quá hạn khi đang có người mua | Không tự hủy | 300/300 được hủy, 0 deadlock | Docker, MySQL, 2 backend |
| Hai admin cùng sửa một sản phẩm | Ghi đè nhau | Một 200, một 409 | 2 backend |
| Một khách gửi 30 đơn cùng lúc | Giữ hết kho | Nhận 10, từ chối 20 | Jar, H2, 23/12 |

## 5. Chịu lỗi và phục hồi

| Sự cố | Chỉ số | Trước | Sau | Nguồn |
|---|---|---:|---:|---|
| Mất 1 backend | Request lỗi | 34,09% | 0% | [Docker, 13/12](../performance/results/20261213T143232Z_multi_instance/REPORT.md) |
| Mất 1 backend | Thời gian gián đoạn | 26,34 giây | 0 giây | Như trên |
| Mất 1 backend | p95 trong lúc mất | – | 3.019 ms | Như trên |
| Redis chết | p50 danh sách sản phẩm | 15 ms khi Redis còn sống | 524 ms khi chưa có circuit breaker | Như trên |
| MySQL chết | p50 khi đọc | 30,0 giây | 3,0 giây | [Docker, 22/12](../performance/results/20261222T154038Z_db_timeouts/REPORT.md) |
| MySQL chết | Lâu nhất khi đọc | 60,0 giây | 4,2 giây | Như trên |
| MySQL chết | `/api/health` còn trả lời | 20/60 | 60/60 | Như trên |
| Mất MySQL chính | Đơn đã báo thành công bị mất | [210](../worklogs/2026-12-15_sonha_db_adr-mysql-replication.md) | 0/2.751 | [Kaggle, 15/12](../performance/results/20261215T160045Z_replication/REPORT.md) |
| Mất MySQL chính | Thời gian chuyển sang replica | – | 25,95 giây | Như trên |
| Mất MySQL chính | Xem sản phẩm thành công | 15,9% | 100% | [Kaggle, 15/12](../performance/results/20261215T192700Z_read_replica/REPORT.md) |
| Khôi phục từ backup | Thời gian | Không có backup | 3,64 giây, dữ liệu khớp | Kaggle, 15/12 |

- Báo cáo gốc của lượt mất 210 đơn ghi nhầm là 0, do script đếm sai lúc đó. ADR replica giải thích cách tìm ra và cách sửa.
- p95 3 giây khi mất một backend là do Nginx chờ 3 giây mới chuyển sang backend còn lại. Ngày 23/12 đã giảm xuống 1 giây và cho các tiến trình
  Nginx dùng chung trạng thái: p95 trong lúc mất từ 2.840 còn 109 ms ([worklog diễn tập](../worklogs/2026-12-23_hieunh_test_failure-drills.md)).
- Circuit breaker có **sau** lượt đo Redis ở trên. Khi có nó, request đầu chậm nhất 0,6 giây, các request sau bỏ qua Redis
  (bài REDIS-01 trong [kịch bản kiểm thử](kich-ban-kiem-thu.md)). Chưa đo lại p50 bằng cùng kịch bản.
- **Diễn tập 23/12** trên máy 3 GB RAM: mất 1 backend vẫn 0% lỗi, nhưng backend chạy lại sau 35–45 giây và chuyển database mất 75,5 giây,
  đều vượt ngưỡng 30 giây. Phần lớn là thời gian khởi động backend: khoảng 43 giây trên máy này, 19–23 giây trên Kaggle.

## 6. Chi phí của cải tiến

| Phần | Cái giá đo được | Trạng thái |
|---|---|---|
| Đọc danh mục từ replica khi MySQL chính bận | Đặt hàng p95 1.300 → 190 ms, nhưng tìm kiếm p95 2.900 → 4.400 ms | Ghi nhận |
| Chép sang replica | Trễ p95 0,8 ms | Ghi nhận |
| Giới hạn thời gian chờ MySQL | Tải hỗn hợp p95 130 → 125 ms, không đáng kể. 100 user tranh một SKU: 0,07–3,34% đơn bị 503; 200 user: có lượt 53% | Ghi nhận |
| Giám sát | CPU backend tăng [6,9–7,5 điểm %](../performance/results/20261223T140043Z_obs/OBS_REPORT.md), ngưỡng 5. Trước khi giảm số đo từ 457 còn 126 chuỗi là 12–32. p95 không đổi | Chưa đạt |

## 7. Chưa đo

| Phần | Kịch bản |
|---|---|
| Sức chứa khi chạy 2 backend và Redis | Chưa có |
| Tìm kiếm, giỏ hàng, Flash Sale khi có tải | Chưa có |

Cách chạy lại: [performance/README.md](../performance/README.md). Phân tích chi tiết các lượt đầu:
[performance/REPORT.md](../performance/REPORT.md).
