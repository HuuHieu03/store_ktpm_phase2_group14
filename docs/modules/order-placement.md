# Đặt hàng

*Đối chiếu: `main` tại `20b19d7`, 23/12/2026. Thuộc tính: đúng dữ liệu, sẵn sàng, hiệu năng. Yêu cầu: NFR-01, 02, 05, 13, 15.*

## 1. Kiến trúc

```mermaid
sequenceDiagram
    participant K as Khách
    participant S as OrderService
    participant D as MySQL
    K->>S: POST /api/orders, kèm Idempotency-Key
    rect rgba(120, 140, 200, 0.15)
        Note over S,D: Một transaction, hạn 5 giây
        S->>D: Khóa dòng khách hàng
        S->>D: Giữ Idempotency-Key
        S->>D: Đếm đơn chờ, tối đa 10
        S->>D: Trừ kho theo id sản phẩm tăng dần
        S->>D: Đọc và khóa giá Flash Sale
        S->>D: Ghi đơn, trừ suất, ghi lịch sử kho
        S->>D: Gắn mã đơn vào Idempotency-Key
    end
    S-->>K: 201 và đơn mới
    K->>S: Gửi lại cùng khóa
    S->>D: Đọc đơn đã tạo
    S-->>K: 200 và đơn cũ, không trừ kho
```

Ba điểm **không được đổi thứ tự**:

- **Trừ kho trước, ghi đơn sau.** Làm ngược lại thì MySQL deadlock hàng loạt do khóa ngoại (đã thử, xem mục 2).
- **Khóa sản phẩm theo id tăng dần**, để hai đơn nhiều món không khóa chéo nhau.
- **Đọc giá Flash Sale sau khi khóa kho**, vì người khác có thể vừa mua mất suất cuối.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-04: một SKU nóng nghẽn vì `SELECT ... FOR UPDATE` | `UPDATE ... SET stock = stock - ? WHERE stock >= ?` | Thao tác nguyên tử |
| VĐ-06: khách timeout rồi gửi lại thì thành hai đơn, trừ kho hai lần | Bảng `idempotency_keys`, ghi cùng transaction với đơn, nhớ 24 giờ | Idempotency Key |
| VĐ-07: đơn chờ khóa tới 50 giây | Hạn 5 giây, quá thì hoàn tác, trả 503 kèm `Retry-After` | Fail fast |
| VĐ-32: một khách giữ hết kho hoặc hết suất Flash Sale | Khóa dòng khách, tối đa 10 đơn chờ và 5 suất mỗi đợt | Giới hạn tài nguyên mỗi khách |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| Ghi đơn trước, trừ kho sau | Đã đo: 50.599 deadlock, 82–88% đơn lỗi, chỉ còn 21–26 đơn/giây |
| Khóa lạc quan, thử lại khi xung đột | Với SKU nóng thì hầu hết lượt đều xung đột và phải thử lại |
| Chia tồn kho thành nhiều phần | Tăng được thông lượng nhưng logic kho phức tạp; để làm sau nếu cần |
| Hàng đợi đặt hàng | Phải đổi API sang bất đồng bộ; tải mục tiêu chưa cần |

## 3. Trade-off

| Được | Mất |
|---|---|
| Không bán vượt, không deadlock | Một SKU nóng vẫn chỉ được khoảng 38–50 đơn/giây |
| Gửi lại an toàn, kể cả khi hai request vào hai backend | Thêm 1 INSERT và 1 UPDATE mỗi đơn; sau 24 giờ khóa hết tác dụng |
| Không ai phải chờ 50 giây | Lúc đông có đơn bị trả 503 dù MySQL khỏe |
| Một khách không chiếm được hết kho | Các đơn của cùng một khách xử lý lần lượt |

## 4. Kết quả trước và sau

**Một SKU nóng.** Kaggle, 100% user cùng mua một sản phẩm, không nghỉ.
[Trước](../../performance/results/20261121T153809Z/REPORT.md) (`462fecf`),
[sau](../../performance/results/20261122T104048Z/REPORT.md) (`a75256d`):

| Số user | Đơn/giây: trước → sau | p95: trước → sau |
|---:|---|---|
| 10 | 43,8 → 42,7 | 290 → 290 ms |
| 50 | 48,4 → 43,1 | 1.100 → 1.400 ms |
| 100 | 49,5 → 46,9 | 2.300 → 2.300 ms |
| 200 | 50,0 → 48,5 | 4.300 → 4.500 ms |

Thông lượng **không tăng**: thời gian chờ nằm ở lúc ghi đĩa khi commit, không nằm ở cách khóa. Cái được là câu lệnh đơn giản hơn
và thứ tự khóa an toàn. Bán vượt: 0 ở cả hai bản (tồn 300, bán đúng 300).

**Trạng thái với ngưỡng 45 đơn/giây (NFR-15): Chưa đạt.** [Bản cuối](../../performance/results/20261223T131108Z_hotspot/REPORT.md) đo ngày 23/12
được 35,3 ở 100 user. Máy đo khác với bảng trên, nên chưa kết luận được là code làm chậm đi.

**Gửi lại đơn.** [Kaggle 08/12](../../performance/results/20261208T122041Z/REPORT.md) (`9285df2`), 50 user, mỗi đơn gửi hai lần:

| | Không có khóa | Có khóa |
|---|---:|---:|
| Đơn trên mỗi khóa | 2,014 | 1,007 |
| Lần gửi lại tạo đơn trùng | 1.903 / 1.903 | 0 / 3.505 |

1,007 chứ không phải 1 vì có 25 đơn đang xử lý dở khi dừng đo; không đơn nào là đơn trùng.

**p95 đặt hàng khi tải hỗn hợp.** Kaggle, 16/11 (`60864d7`) so với 10/12 (`68f47bc`), ngưỡng 200 ms ở 300 user:

| Số user | Trước | Sau | Trạng thái |
|---:|---:|---:|---|
| 300 (tải chuẩn) | 98 ms | 47 ms | Đạt |
| 400 | 190 ms | 60 ms | Đạt |
| 500 | 650 ms | 78 ms | Đạt |

**Bản cuối, đo 23/12** (so với baseline đo lại cùng ngày): 140 → 110 ms ở 300 user, 230 → 150 ms ở 400 user, 710 → 130 ms ở 500 user.
Chi tiết: [results.md, mục 2.1](../results.md#21-bản-cuối-2312).

**Giới hạn mỗi khách.** Jar với H2, 23/12: một khách gửi 30 đơn cùng lúc khi còn 30 món. Trước: giữ hết kho. Sau: 10 đơn được nhận, 20 bị từ chối.

## 5. Hạn chế

- Khóa dòng khách và Flash Sale thêm vào **sau** các lượt đo ở trên, nên chưa biết ảnh hưởng tới thông lượng.
- `Idempotency-Key` là tùy chọn. Client không gửi thì vẫn có thể tạo đơn trùng; trang web của nhóm có gửi.
- H2 không giống MySQL về khóa dòng. Test xanh trên H2 chưa đủ; thay đổi luồng này phải kiểm trên MySQL.
- 200 user cùng mua một SKU: 42,8% đơn bị trả 503 ở bản cuối, có lượt trước đó 53%.

**Nguồn:** [ADR trừ kho nguyên tử](../../worklogs/2026-11-22_sonha_db_adr-atomic-stock-update.md),
[ADR Idempotency-Key](../../worklogs/2026-12-08_sonha_db_adr-idempotency-key.md),
[ADR giới hạn thời gian chờ](../../worklogs/2026-12-22_sonha_infra_adr-db-fail-fast.md),
[giới hạn mua hàng](../../worklogs/2026-12-23_hieunh_db_purchase-limits-client-ip.md).
