# Góc Máy

Ứng dụng React + Vite dùng REST API của Single Store Service. Người mua và quản trị viên dùng chung màn hình đăng nhập. Quyền lấy từ `GET /api/users/me`. Backend kiểm tra quyền trên từng yêu cầu.

## Chạy trên Windows

Cần JDK 21 và Node.js 22.12+ hoặc 24. Đã thử với JDK 21.0.10 và Node.js 24.15.0. Mở hai cửa sổ PowerShell tại thư mục gốc chứa `pom.xml`.

**Cửa sổ 1** chạy Spring Boot với cơ sở dữ liệu H2 trong bộ nhớ.

```powershell
.\mvnw.cmd spring-boot:run
```

Nếu Maven báo thiếu JAVA_HOME, đặt `$env:JAVA_HOME = "C:\Program Files\Java\jdk-21.0.10"` theo đường dẫn JDK thực tế rồi chạy lại. Chờ dòng `Started SalesServiceApplication`. Kiểm tra [danh sách sản phẩm](http://127.0.0.1:18080/api/products).

**Cửa sổ 2** chạy giao diện.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Mở URL Vite in ra, thường là [localhost:5173](http://localhost:5173). Giữ cả hai cửa sổ khi dùng. Lần sau có thể bỏ qua `npm.cmd ci` nếu các thư viện và lockfile không thay đổi.

Với Docker MySQL, đặt `$env:API_TARGET = "http://127.0.0.1:18081"` **trước** khi khởi động Vite. Có thể đặt `API_TARGET=http://127.0.0.1:18081` trong `frontend/.env.local`. Không thêm hậu tố `/api`. Khi triển khai bản tĩnh, cấu hình web server chuyển tiếp `/api/*` sang Spring Boot. Vite chỉ cung cấp proxy cho dev và preview.

## Thêm bộ sản phẩm demo vào H2

H2 mặc định có hai sản phẩm mẫu. Để có thêm bảy sản phẩm minh họa cho cửa hàng, mở PowerShell trong thư mục `frontend` sau khi H2 khởi động và chạy lệnh dưới đây. Chỉ chạy với API H2 thử nghiệm trên máy, tách biệt với dữ liệu nhóm.

```powershell
npm.cmd run demo
```

Lệnh trên dùng cổng H2 mặc định 18080. Nếu chạy H2 ở cổng 18764, dùng `npm.cmd run demo -- 18764`. Script đăng nhập bằng admin H2 mẫu, bỏ qua SKU đang bán đã tồn tại và tạo SKU mới qua API. Tải lại cửa hàng sau khi nạp. Mỗi lần khởi động lại H2, dữ liệu thử sẽ mất. Giao diện hoạt động độc lập với bước nạp này.

## Demo trong 3 phút

1. Mở cửa hàng, thử tìm “chuột”, bấm vào tên sản phẩm để xem giá và tồn kho. Đăng ký bằng một email thử nghiệm và mật khẩu từ 8 ký tự. API đăng ký chỉ tạo tài khoản khách hàng.
2. Thêm chuột vào giỏ, tăng số lượng lên 2 và kiểm tra tổng 900.000 đồng theo dữ liệu H2 ban đầu. Nhập thông tin giả để đặt đơn. Ghi lại mã đơn, kiểm tra giỏ trống và trạng thái **Chờ xác nhận**.
3. Mở cửa sổ riêng tư và đăng nhập quản trị H2 bằng `admin@example.com` / `Admin@123`. Đây là tài khoản mẫu trong `SeedDataConfig.java`. MySQL dùng tài khoản do nhóm cấu hình riêng.
4. Trong **Quản lý đơn**, tìm theo mã, mở đơn, xác nhận, chuyển sang đang giao và hoàn tất. Mở lại để xem lịch sử. Tại cửa sổ khách, bấm **Đơn hàng** để tải lại.
5. Dùng **Mua ngay** tạo đơn khác. Hủy lúc đơn còn chờ xác nhận. Quay lại **Sản phẩm & kho** ở phía quản trị, mở **Kho** để kiểm tra dòng hoàn kho. Thử thêm mặt hàng riêng, sửa giá, nhập kho bằng số dương và xuất bằng số âm.
6. H2 xóa dữ liệu khi dừng JVM. Chỉ dùng thông tin thử nghiệm. Dừng mỗi tiến trình bằng Ctrl+C.

## Kiểm thử

Chạy trong thư mục `frontend`.

```powershell
npm.cmd test
npm.cmd run build
```

Các kiểm thử Node chạy độc lập với Spring. Phần demo phía trên dùng API thật. Kết quả build ở `dist/`, đã bỏ qua trong Git cùng với `node_modules/`.

## Đọc mã nguồn

| Tệp trong src | Trách nhiệm |
| --- | --- |
| main.jsx | Đăng nhập, đăng ký, hồ sơ, đổi mật khẩu, đăng xuất, điều hướng theo vai trò |
| api.js | HTTP, Bearer token, thời gian chờ, lỗi, tham số tìm kiếm và khóa đặt đơn |
| ShopHeader.jsx | Thanh điều hướng, tìm kiếm gợi ý theo tên hoặc SKU, phím tắt / |
| Catalog.jsx, catalog.js | Banner, danh mục, bộ lọc, sắp xếp, yêu thích và phân trang |
| Store.jsx | Chi tiết, giỏ hàng, mua ngay và đặt từ giỏ |
| Admin.jsx | Thêm, sửa, ngừng bán sản phẩm, điều chỉnh và xem lịch sử kho |
| Orders.jsx | Đơn cá nhân và quản trị, lọc mã và trạng thái, cập nhật và xem lịch sử |
| domain.js | Quy tắc hiển thị hành động, số lượng và tiền |
| ui.jsx | Hộp thoại, tìm kiếm, phân trang, tải lại và hủy yêu cầu cũ |
| Art.jsx, style.css | Ánh xạ ảnh minh họa và bố cục theo kích thước màn hình |

## Quyết định kỹ thuật và giới hạn

- JWT nằm trong `sessionStorage` của tab. Mở hai cửa sổ độc lập để demo hai vai trò. Đăng xuất xóa phiên tại máy và gọi API thu hồi. Hiệu lực thu hồi phía máy chủ phụ thuộc cấu hình backend.
- Khi gửi lại cùng dữ liệu trong một hộp đặt hàng còn mở, FE dùng lại `Idempotency-Key`. Nếu đã đóng hộp hoặc tải lại trang sau lỗi mạng, hãy kiểm tra đơn đã tạo trước khi đặt tiếp.
- Khi đổi trạng thái đơn, FE gửi `expectedStatus`. Nếu dữ liệu cũ, màn hình tải lại sau phản hồi lỗi. Đơn hoàn tất dùng `COMPLETED` theo enum Java.
- FE kiểm tra lại phiên bản trước khi sửa sản phẩm. API PUT chưa có điều kiện phiên bản nguyên tử, nên thay đổi đồng thời vẫn có thể xảy ra. Nên dùng **Kho** để nhập hoặc xuất theo số lượng chênh lệch.
- API chưa có URL ảnh và trường danh mục. Bộ ảnh minh họa tạo bằng AI trong `public/images` gắn với 9 SKU demo. Các SKU khác dùng biểu tượng hộp và được phân loại theo tên. Danh sách chỉ trả sản phẩm ACTIVE, nên giao diện chưa có khôi phục sản phẩm ngừng bán.
- Cửa hàng nhỏ đọc các trang API theo lô 100 sản phẩm trước khi tìm không dấu, lọc và sắp xếp. Với danh mục lớn, nên bổ sung lọc và sắp xếp phía server. Trang quản trị dùng tìm kiếm và phân trang của backend.
- Danh sách yêu thích lưu mã SKU trong localStorage và dùng chung cho trình duyệt hiện tại. Danh sách này chưa đồng bộ theo tài khoản.
- Điều hướng lưu trong bộ nhớ. Tải lại trang mở danh mục mặc định của vai trò hiện tại. Khi cần cập nhật từ cửa sổ khác, bấm lại mục tương ứng trên thanh điều hướng.
