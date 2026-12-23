# Tồn kho

*Đối chiếu: `main` tại `20b19d7`, 23/12/2026. Thuộc tính: đúng dữ liệu. Yêu cầu: NFR-01, 05 và quy tắc BR-1, BR-2.*

## 1. Kiến trúc

```mermaid
flowchart LR
    A["Admin<br/>điều chỉnh kho"] --> IS["InventoryService"]
    O["Đặt hàng"] --> P[("products<br/>stock_quantity")]
    H["Hủy đơn"] --> P
    IS --> P
    O --> V[("inventory_movements<br/>lịch sử kho")]
    H --> V
    IS --> V
    J["DataConsistencyJob<br/>5 phút một lần"] -. "so sánh" .-> P
    J -. "so sánh" .-> V
    J --> AL["Cảnh báo DataMismatch"]
```

- Tồn hiện tại nằm ở `products`. Mỗi lần đổi đều ghi một dòng lịch sử **trong cùng transaction**.
- Mỗi dòng lịch sử có số trước, số sau, lý do và người làm. Database từ chối dòng có số sau khác số trước cộng thay đổi.
- Loại biến động: tồn đầu, bán, hoàn khi hủy, admin tăng hoặc giảm.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-10: lịch sử kho trả về toàn bộ; mỗi lần điều chỉnh lại tải hết để tìm dòng vừa ghi | Phân trang, tối đa 100 dòng; đọc lại dòng vừa ghi bằng mã tham chiếu | Phân trang, giảm lượng dữ liệu phải đọc |
| VĐ-11: sửa sản phẩm ghi đè được số tồn | Bỏ tồn kho khỏi `PUT`, bỏ `PATCH .../stock`; chỉ còn API điều chỉnh tăng hoặc giảm | Audit log, một đường ghi duy nhất |
| VĐ-36: kho lệch thì không ai biết vì API vẫn trả 200 | Job đối soát chạy 5 phút một lần, lệch thì bật cảnh báo | Monitor |

**Bốn phép đối soát:** tồn kho bằng tổng biến động; tổng tiền đơn bằng tổng các món; đơn còn hiệu lực trừ đúng kho và đơn hủy hoàn đủ;
số suất Flash Sale đã bán bằng tổng trong các đơn.

**Hai lựa chọn cần biết lý do**

| Lựa chọn | Lý do |
|---|---|
| Admin điều chỉnh kho vẫn dùng `SELECT ... FOR UPDATE`, không đổi sang `UPDATE` nguyên tử như đặt hàng | Đường này ít tải, và hai cách khóa chạy đúng cùng nhau |
| Đối soát thêm theo từng đơn, không chỉ so tồn kho với lịch sử | Hoàn kho hai lần làm cả tồn kho và lịch sử cùng tăng, nên phép so đầu không thấy lệch |

## 3. Trade-off

| Được | Mất |
|---|---|
| Mọi thay đổi kho đều truy được người làm và lý do | Mỗi thay đổi tốn thêm một INSERT |
| Phát hiện sai lệch dù API không báo lỗi | Phát hiện chậm tối đa khoảng 5 phút; hai backend cùng chạy job |
| Lịch sử dài vẫn tải nhanh | Client phải đọc theo trang (đổi dạng response) |

## 4. Kết quả trước và sau

| Bài kiểm | Trước | Sau | Môi trường |
|---|---|---|---|
| Xem lịch sử của sản phẩm có 45 dòng | Trả cả 45 | 3 trang | Test tự động, H2 |
| Cộng mọi biến động, so với tồn hiện tại | – | Khớp | 2 backend, H2, 22/12 |
| Cố tình cộng 1 vào tồn kho | Không ai biết | Cảnh báo bật | Docker, MySQL, 23/12 |

**Thời gian đối soát** trên MySQL với 100.000 đơn và 330.400 dòng lịch sử (giới hạn mỗi câu 10 giây):

| Phép so | Thời gian |
|---|---:|
| Tồn kho | 1,1–1,2 giây |
| Tổng tiền | 1,4–1,6 giây |
| Hoàn kho theo đơn | 2,2–5,1 giây |
| Suất Flash Sale | dưới 0,1 giây |

## 5. Hạn chế

- Đối soát quét cả bảng, nên dữ liệu lớn hơn nhiều thì phải thu hẹp khoảng thời gian hoặc đọc từ replica.
- Không phát hiện được đơn trùng, vì khách có quyền mua hai lần giống nhau. Phần đó do
  [`Idempotency-Key`](order-placement.md) lo.
- Đối soát chỉ báo, không tự sửa. Admin sửa bằng API điều chỉnh kho.

**Nguồn:** [L3](../../worklogs/2026-12-10_hieunh_arch_l3-admin-product-inventory.md),
[job đối soát](../../worklogs/2026-12-23_hieunh_performance_lean-metrics.md),
mục 5.3 của [yeu-cau-va-chi-so.md](../yeu-cau-va-chi-so.md).
