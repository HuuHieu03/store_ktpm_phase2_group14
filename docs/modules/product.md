# Sản phẩm và Flash Sale

*Đối chiếu: `main` tại `20b19d7`, 23/12/2026. Thuộc tính: hiệu năng, đúng dữ liệu. Yêu cầu: NFR-04, 06, 12.*

## 1. Kiến trúc

```mermaid
flowchart LR
    K["Khách"] --> PS["ProductService"]
    PS --> PC["ProductCatalog<br/>port chỉ đọc"]
    PC --> RC[("Redis<br/>chi tiết 30 giây, trang 10 giây")]
    RC -- "không có trong cache" --> DB[("MySQL chính<br/>hoặc replica khi bật")]
    AD["Admin"] --> UP["Sửa sản phẩm<br/>kèm version"]
    UP --> M[("MySQL chính")]
    UP -. "xóa cache sau commit" .-> RC
    FS["GET /api/flash-sales"] --> LC["Bộ nhớ của backend<br/>5 giây"] --> M
```

- Cache xóa **sau khi commit**, nên request khác không kịp đọc giá cũ rồi ghi lại vào cache.
- Xóa mọi trang danh sách bằng cách tăng một số thế hệ (`product:pages:gen`), không phải quét khóa trong Redis.
- Giỏ hàng và đặt hàng không dùng cache: giá và tồn kho luôn đọc từ MySQL chính.
- `PriceCalculator` là nơi duy nhất quyết định giá, cho cả giỏ hàng và đơn.

**Flash Sale:** admin đặt giá, khung giờ và số suất. Một sản phẩm không có hai đợt trùng giờ. Khách gửi kèm tổng tiền đã thấy;
nếu giá đã đổi thì server trả 409 để khách xem lại. Suất được trừ cùng transaction với đơn và hoàn lại khi hủy.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-01: 75% lượt gọi là xem sản phẩm, lượt nào cũng đọc MySQL | Cache chi tiết và trang danh sách trong Redis | Cache-aside |
| VĐ-11: `PUT` ghi đè số tồn và không kiểm phiên bản | Bắt buộc gửi `version`, lệch thì 409; tồn kho chỉ đổi qua điều chỉnh kho | Optimistic concurrency |
| VĐ-09: tìm bằng `LIKE '%từ khóa%'` không dùng được index | Mới giảm bằng cache trang kết quả | Cache-aside |
| VĐ-30: giá Flash Sale tính ở cả giỏ hàng và đặt hàng | Gom về `PriceCalculator` | Single source of truth |
| VĐ-31: mỗi trang mở hỏi danh sách Flash Sale 15 giây một lần | Giữ trong bộ nhớ 5 giây; nhiều người hỏi cùng lúc chỉ tốn một câu SQL | Cache-aside |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| Xóa toàn bộ cache mỗi lần ghi (bản đầu) | Mỗi đơn hàng làm mất cả cache; đổi sang xóa đúng sản phẩm |
| Cache hai tầng: RAM và Redis | Phải đồng bộ hai tầng giữa các backend, phức tạp hơn mức cần |
| Strategy cho các loại giảm giá | Hiện chỉ có một loại; khi có loại thứ hai thì tách ở `PriceCalculator` |

## 3. Trade-off

| Được | Mất |
|---|---|
| Xem sản phẩm nhanh, MySQL nhẹ tải | Sửa giá khi Redis đang chết thì khách có thể thấy giá cũ tối đa 30 giây sau khi Redis chạy lại |
| Hai admin không ghi đè nhau | `version` tăng cả khi bán hàng, nên form mở lâu dễ bị 409 |
| Mở nhiều trang Flash Sale không tốn thêm SQL | Số suất còn lại hiển thị có thể trễ tối đa 5 giây |
| Giá lúc đặt luôn đúng | Đặt hàng phải đọc lại giá trong transaction |

## 4. Kết quả trước và sau

**p95 khi có tải.** Kaggle, [16/11](../../performance/results/20261116T145327Z/REPORT.md) (`60864d7`) so với
[10/12](../../performance/results/20261210T032612Z/REPORT.md) (`68f47bc`). Yêu cầu là không quá 100 ms ở 300 user:

| Số user | Danh sách: trước → sau | Chi tiết: trước → sau | Trạng thái |
|---:|---|---|---|
| 300 (tải chuẩn) | 42 → 8 ms | 44 → 7 ms | Đạt |
| 400 | 150 → 12 ms | 140 → 14 ms | Đạt |
| 500 | 550 → 20 ms | 530 → 17 ms | Đạt |

Lượt đo này dùng một backend với cache trong RAM (Caffeine), chưa phải Redis.

**Bản cuối, đo 23/12** (so với baseline đo lại cùng ngày): p95 danh sách 56 → 20 ms ở 300 user, 190 → 56 ms ở 400 user,
640 → 51 ms ở 500 user. Chi tiết: [results.md, mục 2.1](../results.md#21-bản-cuối-2312).

**Tính đúng**

| Bài kiểm | Trước | Sau |
|---|---|---|
| Hai admin sửa cùng một phiên bản | Người sau ghi đè người trước | Một 200, một 409 |
| Sửa giá ở backend 1, đọc ở backend 2 | Chỉ có 1 backend | Thấy giá mới ngay |
| 8 người tranh suất Flash Sale cuối, 10 vòng | Chưa có Flash Sale | Mỗi vòng đúng 1 đơn giá ưu đãi, 7 lần 409 |

Bài Flash Sale chạy trên máy cá nhân với MySQL 9.0.1 và một backend; số liệu ở
[PR #23](https://github.com/HuuHieu03/store_ktpm_phase2_group14/pull/23).

## 5. Hạn chế

- Tìm kiếm với từ khóa chưa có trong cache vẫn quét cả bảng. **Chưa đo** tìm kiếm và mua Flash Sale khi có tải; danh sách Flash Sale đã đo.
- Khi hai sản phẩm cùng có Flash Sale, đơn của sản phẩm này có thể phải chờ đơn của sản phẩm kia: thử một lần thấy chờ 3,15 giây.
  Chưa đo dưới tải.

**Nguồn:** [ADR Flash Sale](../../worklogs/2026-12-23_hieunh_db_adr-flash-sale.md),
[cache Caffeine](../../worklogs/2026-11-18_dagoustic_perf_caffeine-product-cache.md),
[chuyển sang Redis](../../worklogs/2026-12-08_dagoustic_arch_multi-instance-redis-cache.md),
[khóa lạc quan cho sản phẩm (L3)](../../worklogs/2026-12-10_hieunh_arch_l3-admin-product-inventory.md),
[cache Flash Sale](../../worklogs/2026-12-23_hieunh_performance_lean-metrics.md),
[Flash Sale chờ chéo](../../worklogs/2026-12-22_sonha_infra_adr-db-fail-fast.md).
