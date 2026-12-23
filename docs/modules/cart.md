# Giỏ hàng

*Đối chiếu: `main` tại `20b19d7`, 23/12/2026. Thuộc tính: đúng dữ liệu. Yêu cầu: NFR-05 và quy tắc BR-2, BR-8, BR-9.*

## 1. Kiến trúc

```mermaid
flowchart LR
    K["Khách"] --> CS["CartService"]
    CS -- "thêm, sửa số lượng" --> UP["Một câu upsert<br/>khóa chính: khách + sản phẩm"]
    UP --> D[("cart_items")]
    CS -- "xem giỏ" --> PR["PriceCalculator<br/>giá hiện tại"]
    CS -- "thanh toán" --> TX
    subgraph TX["Một transaction"]
        direction LR
        A["Khóa khách"] --> B["Giữ Idempotency-Key"] --> C["Khóa giỏ"] --> O["Đặt hàng"] --> X["Xóa giỏ"]
    end
```

- `PUT` **đặt lại** số lượng, không cộng dồn, nên gửi lại nhiều lần vẫn ra cùng kết quả.
- Thanh toán giỏ dùng lại luồng [đặt hàng](order-placement.md). Đặt hàng lỗi thì giỏ còn nguyên.
- Khóa chống trùng được giữ **trước** khi khóa giỏ. Làm ngược lại thì request gửi lại sẽ thấy giỏ đã trống và báo lỗi, thay vì trả đơn cũ.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-12: kiểm "đã có chưa" rồi mới ghi, nên hai request cùng lúc thì một cái nhận 409 | `INSERT ... ON DUPLICATE KEY UPDATE` | Thao tác nguyên tử |
| VĐ-12: giỏ nhận bao nhiêu loại cũng được | Tối đa 50 loại (`CART_MAX_PRODUCTS`), quá thì 409 | Giới hạn tài nguyên mỗi khách |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| `SELECT ... FOR UPDATE` trước khi ghi | Món chưa có trong giỏ thì không có dòng nào để khóa |
| Bắt lỗi trùng khóa rồi `UPDATE` | Thêm nhánh xử lý lỗi mà không bỏ được nguyên nhân |
| Gửi lại cả request | Che lỗi chứ không sửa |

## 3. Trade-off

| Được | Mất |
|---|---|
| Bấm nhanh hai lần không còn lỗi | Câu SQL riêng của MySQL (H2 chạy được ở chế độ MySQL) |
| Không cần sửa API hay service | Không phân biệt được "thêm mới" với "sửa" |
| Giỏ không giữ hàng, nên không ai chiếm kho bằng giỏ | Hàng có thể hết trước khi khách thanh toán; lúc đó khách nhận 409 |

## 4. Kết quả trước và sau

| Bài kiểm | Trước | Sau | Môi trường |
|---|---|---|---|
| 200 lượt, mỗi lượt 2 request cùng thêm một món mới | 199 lượt có lỗi 409 | 0 lượt lỗi | Docker, MySQL 8.4, 2 backend |
| 50 lượt thanh toán song song với thêm món | – | 0 lượt sai, 0 lỗi 5xx, 0 deadlock | Docker, MySQL 8.4 |
| Thêm 55 loại sản phẩm | Nhận cả 55 | Nhận 50, từ chối 5 | Jar, H2 |

Bài thứ nhất chạy lại trong CI với 50 lượt.

## 5. Hạn chế

- Kịch bản tải không gọi API giỏ hàng, nên **chưa đo** độ trễ khi đông khách.
- Giỏ không giữ chỗ tồn kho. Đây là chủ ý, xem mục 3.

**Nguồn:** [ADR L4](../../worklogs/2026-12-21_sonha_db_adr-cart-upsert.md),
[giới hạn mỗi khách](../../worklogs/2026-12-23_hieunh_db_purchase-limits-client-ip.md).
