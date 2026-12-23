# Yêu cầu, thuộc tính chất lượng, chỉ số đánh giá và giám sát

Ngày 23/12/2026, nhánh `fix/purchase-limits-client-ip` (`dc65542`). Đọc theo thứ tự:

> Chức năng (mục 1) → thuộc tính nào quan trọng nhất (mục 2) → yêu cầu phi chức năng có ngưỡng (mục 3)
> → chỉ số đánh giá (mục 4) → giám sát khi vận hành (mục 5) → chỗ còn hở (mục 6)

Nguồn yêu cầu, ghi ở cột "Nguồn":

- **ĐT**: đặc tả Phase 1.
- **Sheet**: sheet tiến độ, cột "Xong khi (đo được)" và các mã SLO.
- **Đề xuất**: đặt ra trong Phase 2. **Hiếu chốt 23/12.**

## 1. Yêu cầu chức năng

Hệ thống bán hàng của **một cửa hàng**, mỗi sản phẩm có **một nguồn tồn kho**, không thanh toán online.
Cột "Kiểm" là mã trong [kich-ban-kiem-thu.md](kich-ban-kiem-thu.md).

| Mã | Vai trò | Hệ thống cho phép | Nguồn | Kiểm |
|---|---|---|---|---|
| FR-01 | Khách vãng lai | Xem danh sách, tìm theo từ khóa, xem chi tiết sản phẩm đang bán | ĐT | CACHE-01, PAGE-01 |
| FR-02 | Khách vãng lai | Đăng ký (luôn là khách hàng), đăng nhập | ĐT | AUTH-01 |
| FR-03 | Đã đăng nhập | Xem tài khoản, đổi mật khẩu, đăng xuất một hoặc mọi thiết bị | ĐT; đăng xuất: Đề xuất | AUTH-05, AUTH-06 |
| FR-04 | Khách hàng | Thêm, sửa số lượng, xóa món trong giỏ; thấy món nào hết hàng | ĐT, Sheet | CART-02, CART-03, UI-02 |
| FR-05 | Khách hàng | Đặt hàng trực tiếp hoặc từ giỏ | ĐT | CART-01, ORDER-01, UI-04 |
| FR-06 | Khách hàng | Xem, tìm đơn của mình theo mã hoặc trạng thái; hủy đơn đang chờ | ĐT | ORDER-05, STATUS-01, UI-03 |
| FR-07 | Mọi người | Xem Flash Sale đang và sắp diễn ra, mua theo giá ưu đãi | Đề xuất | CI (`FlashSaleApiTest`) |
| FR-08 | Admin | Thêm, sửa, ngừng bán sản phẩm | ĐT | L3-01, UI-06 |
| FR-09 | Admin | Điều chỉnh kho kèm lý do, xem lịch sử kho | ĐT | STOCK-01 |
| FR-10 | Admin | Xem, tìm mọi đơn; chuyển trạng thái; xem lịch sử trạng thái | ĐT; lịch sử: Đề xuất | STATUS-02, STATUS-03, UI-05 |
| FR-11 | Admin | Tạo và dừng Flash Sale | Đề xuất | CI (`FlashSaleApiTest`) |
| FR-12 | Hệ thống | Tự hủy đơn chờ quá 30 phút và hoàn kho | Đề xuất | STATUS-04 |

### 1.1 Quy tắc nghiệp vụ luôn phải đúng

Đây là phần nối chức năng với chất lượng: vi phạm một dòng là sai tiền hoặc sai hàng, dù API vẫn trả 200.

| Mã | Quy tắc |
|---|---|
| BR-1 | Tồn kho không bao giờ âm; tồn hiện tại bằng tổng mọi biến động kho |
| BR-2 | Đơn, trừ kho, lịch sử kho và xóa giỏ cùng thành công hoặc cùng không |
| BR-3 | Gửi lại cùng một yêu cầu đặt hàng chỉ tạo một đơn |
| BR-4 | Tổng tiền do máy chủ tính; tên và giá trong đơn không đổi khi sản phẩm đổi sau đó |
| BR-5 | Đơn chỉ đi `PENDING → CONFIRMED → SHIPPING → COMPLETED`; hủy được khi chưa giao, khách chỉ hủy được khi `PENDING` |
| BR-6 | Hủy đơn hoàn kho và hoàn suất Flash Sale đúng một lần |
| BR-7 | Số suất đã bán không vượt số suất của Flash Sale; hai đợt của cùng sản phẩm không trùng giờ |
| BR-8 | Khách chỉ thấy và sửa được giỏ, đơn của mình |
| BR-9 | Mỗi khách tối đa 10 đơn chờ, 5 suất mỗi đợt Flash Sale, 50 loại trong giỏ (cấu hình được) |

## 2. Thuộc tính chất lượng: cái nào bắt buộc

Xếp hạng dựa trên đặc điểm của hệ thống, không phải theo danh sách chuẩn.

| Đặc điểm của cửa hàng này | Kéo theo thuộc tính |
|---|---|
| Một nguồn tồn kho, nhiều người mua cùng lúc, có Flash Sale | Đúng dữ liệu |
| Mạng chập chờn, khách bấm lại hoặc trình duyệt gửi lại | Đúng dữ liệu |
| Web là nơi nhận đơn; hệ thống ngừng là không có đơn | Sẵn sàng |
| 75% lượt gọi là xem sản phẩm (tải giả định của ĐT) | Hiệu năng đọc |
| Nhiều người dồn vào một sản phẩm khi giảm giá | Hiệu năng ghi vào một SKU |
| Giữ tên, số điện thoại, địa chỉ của khách; admin sửa được giá và kho | Bảo mật |

| Hạng | Thuộc tính | Nghĩa ở hệ thống này | Mức |
|---|---|---|---|
| 1 | **Đúng dữ liệu** | Kho, tiền, đơn không sai kể cả khi tranh chấp, gửi lại hoặc lỗi giữa chừng | Bắt buộc |
| 2 | **Sẵn sàng và phục hồi** | Mất một thành phần vẫn bán được, hoặc trở lại nhanh | Bắt buộc |
| 3 | **Hiệu năng và sức chứa** | Nhanh ở mức tải dự kiến; vượt tải thì từ chối bớt chứ không sập | Bắt buộc |
| 4 | **Bảo mật** | Không xem hay sửa được dữ liệu người khác, không dò được mật khẩu | Bắt buộc, mức cơ bản |
| 5 | Quan sát được | Biết hỏng ở đâu trong dưới 30 giây | Hỗ trợ 1–4 |
| 6 | Dễ sửa, dễ kiểm thử | Sửa một phần không làm hỏng phần khác | Hỗ trợ 1–4 |

**Khi hai thuộc tính xung đột, hạng cao hơn thắng.** Các quyết định đã theo quy tắc này:

| Xung đột | Đã chọn | Cái giá |
|---|---|---|
| Đúng dữ liệu và thông lượng | Khóa dòng sản phẩm tới khi ghi xong đơn | Một SKU nóng chỉ bán được khoảng 40 đơn/s |
| Đúng dữ liệu và sẵn sàng | Mất MySQL thì báo lỗi, không nhận đơn tạm | Không đặt được hàng khi MySQL chết |
| Sẵn sàng và bảo mật | Redis chết thì vẫn cho dùng token | Token đã đăng xuất có thể dùng tiếp tới khi hết hạn (tối đa 15 phút) |
| Hiệu năng mua hàng và đăng nhập | Quá tải thì từ chối đăng nhập trước (503) | Khách mới khó vào lúc cao điểm |

Dòng thứ ba đúng theo thứ hạng nhưng để lại một lỗ hổng bảo mật: chấp nhận tạm từ 23/12, xem câu 2 mục 5 của
[kế hoạch](ke-hoach.md).

**Không đặt mục tiêu trong Phase 2:** tự động chuyển database, nhiều cửa hàng, thanh toán online, mở rộng vượt 1000 user,
cam kết uptime kiểu 99,9%.

## 3. Yêu cầu phi chức năng

Mỗi dòng là một tình huống kiểm được. "Tải chuẩn" là 300 user ảo, mỗi user nghỉ 1–3 giây, tương đương khoảng 143
request/giây: 60% danh sách, 15% chi tiết, 10% đăng nhập, 10% đơn của tôi, 5% đặt hàng.

### Đúng dữ liệu

| Mã | Tình huống | Hệ thống phải | Nguồn | Hiện trạng |
|---|---|---|---|---|
| NFR-01 | Số người mua cùng lúc nhiều hơn tồn kho | Không bán vượt tồn, 0 đơn sai | Sheet, S4 | Đạt |
| NFR-02 | Khách hết thời gian chờ và gửi lại cùng `Idempotency-Key` | 1 đơn, trừ kho 1 lần | Sheet | Đạt |
| NFR-03 | Khách hủy, admin xác nhận và job hết hạn chạy cùng lúc | Một bên thắng, hoàn kho đúng 1 lần | ĐT 6.6 | Đạt |
| NFR-04 | Hai admin cùng sửa một sản phẩm | Một người thành công, người kia nhận 409 | Sheet | Đạt |
| NFR-05 | Lỗi giữa chừng khi đặt hàng | Không để lại đơn hay trừ kho một phần | ĐT 7.4 | Đạt |
| NFR-06 | Đổi giá ở một backend, đọc ở backend kia | Thấy giá mới ngay; dưới 1 giây nếu đọc từ replica | Sheet | Đạt, trừ khi Redis vừa hỏng (tối đa 30 giây) |

### Sẵn sàng và phục hồi

| Mã | Tình huống | Hệ thống phải | Nguồn | Hiện trạng |
|---|---|---|---|---|
| NFR-07 | Tải chuẩn, một trong hai backend chết | ≥ 99% request thành công, phục hồi ≤ 30 giây | Đề xuất | 23/12: 0% lỗi; phục hồi 35–45 giây, **chưa đạt** (13/12: 12,5 giây) |
| NFR-08 | Redis chết | Vẫn xem, đăng nhập, đặt hàng được | Đề xuất | Đạt |
| NFR-09 | MySQL dừng rồi chạy lại | Báo lỗi trong 5 giây thay vì treo; tự sẵn sàng lại ≤ 30 giây | Sheet; ngưỡng: Đề xuất | Đạt: 4,2 giây; 2,8 giây |
| NFR-10 | Mất hẳn MySQL chính | Chuyển sang replica bằng tay ≤ 30 giây từ lúc bắt đầu chạy | Đề xuất | 15/12: 26 giây. **23/12 chưa đạt**: 75,5 giây trên máy cá nhân 3 GB RAM |
| NFR-11 | Như NFR-10 | Mất ít nhất có thể số đơn đã báo thành công | Đề xuất | Lần diễn tập mất 0 đơn, **nhưng không bảo đảm** vì chép bất đồng bộ |

### Hiệu năng và sức chứa

| Mã | Tình huống | Hệ thống phải | Nguồn | Hiện trạng |
|---|---|---|---|---|
| NFR-12 | Tải chuẩn | p95: xem sản phẩm và đơn của tôi ≤ 100 ms | Sheet, S2 | Đạt 23/12: 6–20 và 13–33 ms |
| NFR-13 | Tải chuẩn | p95: đặt hàng ≤ 200 ms, đăng nhập ≤ 500 ms | Đề xuất | Đạt 23/12 khi backend đã chạy nóng: 45–110 và 150–440 ms. Ngay sau khởi động, đăng nhập tới 690 ms |
| NFR-14 | Tăng dần số user | Đạt NFR-07, 12, 13 tới ít nhất 300 user | Sheet | Đạt 23/12: 300 user, 1 backend. Từ 400 thì đăng nhập vượt 500 ms |
| NFR-15 | 100 người cùng mua một SKU | ≥ 45 đơn/giây, mục tiêu 60 | Sheet, S5 | **Chưa đạt**: 35,3 (23/12). Phụ thuộc nhiều vào ổ đĩa của máy đo |
| NFR-16 | Vượt sức chứa rồi giảm về 300 user | Không sập, trở lại như trước mà không cần khởi động lại | Đề xuất | Đạt 23/12: tới 1000 user rồi về 300, hết lỗi |
| NFR-17 | Tải chuẩn trong 30 phút | Độ trễ và bộ nhớ không tăng dần | Sheet | Đạt 23/12: p95 90–97 ms, backend giữ 657 MB |

### Bảo mật

| Mã | Tình huống | Hệ thống phải | Nguồn | Hiện trạng |
|---|---|---|---|---|
| NFR-18 | Gọi API khi chưa đăng nhập, sai vai trò, hoặc hỏi đơn của người khác | 401, 403, 404; không lộ dữ liệu | ĐT 6.6 | Đạt |
| NFR-19 | Dò mật khẩu từ một IP, kể cả giả header | 429 sau 20 lần/phút, tính chung hai backend | Sheet | Đạt |
| NFR-20 | Đăng xuất hoặc đổi mật khẩu | Token cũ bị từ chối ngay trên mọi backend | Sheet | Đạt, **trừ khi Redis đang chết** |
| NFR-21 | Chạy bản triển khai mà quên đặt khóa bí mật | Không khởi động | Sheet | Đạt với Compose và profile `mysql` |
| NFR-25 | Bot gọi thẳng API đăng nhập hoặc đăng ký, từ nhiều IP | 403 khi thiếu mã xác minh người thật; mất Cloudflare thì vẫn đăng nhập được | Đề xuất (bước 7) | Đạt 23/12 với khóa thật; lúc mất Cloudflare mới kiểm bằng test. Tắt mặc định |
| NFR-26 | Quét cổng máy chủ | Chỉ thấy cổng web; các thành phần khác không vào được từ ngoài Docker | Đề xuất (bước 5) | Đạt 23/12, kiểm trong CI |

### Quan sát được và dễ sửa

| Mã | Tình huống | Hệ thống phải | Nguồn | Hiện trạng |
|---|---|---|---|---|
| NFR-22 | Một thành phần hỏng | Cảnh báo bật ≤ 30 giây; dò được request lỗi bằng mã tra cứu | Đề xuất (OBS-01) | Đạt 22/12: chậm nhất 14,3 giây |
| NFR-23 | Bật giám sát | Tốn thêm không quá 5 điểm % CPU | Đề xuất (OBS-01) | **Chưa đạt**: 6,9–7,5 điểm % (23/12; trước khi rút gọn 12–32) |
| NFR-24 | Sửa code | 4 luật kiến trúc và toàn bộ test xanh mới được vào `main` | Sheet | Đạt |

## 4. Chỉ số đánh giá

Một chỉ số được giữ khi nó trả lời thẳng một thuộc tính bắt buộc ở mục 2 và không chỉ số nào khác trả lời thay.
Mã M1–M6 giữ như trước. Thay đổi so với bản trước:

- **Thêm M7**: bảo mật là thuộc tính bắt buộc nhưng trước đây không có chỉ số nào.
- **Chuyển "đơn bị mất khi mất database" từ M5 sang M6**: M5 chỉ nói về lúc hệ thống hoạt động, và vì chép bất đồng bộ nên
  không thể hứa bằng 0.

| Thuộc tính | Mã | Chỉ số | Ngưỡng | Đo gần nhất | Kiểm yêu cầu |
|---|---|---|---|---|---|
| Đúng dữ liệu | **M5** | Số sai lệch: bán vượt tồn, đơn trùng, 4 phép đối soát ở mục 5.3 | 0 | 0 bán vượt, 0 đơn trùng, 0 kho lệch (23/12) | NFR-01 đến 05 |
| Sẵn sàng | **M1** | Availability: % request không lỗi 5xx, không timeout | ≥ 99% ở tải chuẩn, kể cả khi tắt một backend | 100% ở 300 user trong 30 phút; 100% khi tắt một backend (23/12) | NFR-07, 08 |
| Sẵn sàng | **M6** | Thời gian phát hiện và phục hồi; số đơn mất khi mất database | ≤ 30 giây; ≤ 30 giây; ghi lại, không hứa bằng 0 | Mục 4.1 | NFR-07 đến 11, 22 |
| Hiệu năng | **M2** | p95 theo nhóm API ở tải chuẩn | Xem ≤ 100 ms, đặt hàng ≤ 200, đăng nhập ≤ 500 | 6–20 và 13–33; 45–110; 150–440 ms (23/12) | NFR-12, 13 |
| Hiệu năng | **M3** | Sức chứa: số user lớn nhất còn đạt M1 và M2 | ≥ 300 | 300 (1 backend, 23/12) | NFR-14, 16 |
| Hiệu năng | **M4** | Đơn/giây trên một SKU nóng | ≥ 45 | 35,3: **chưa đạt** (23/12) | NFR-15 |
| Bảo mật | **M7** | Số bài kiểm AUTH, RATE, REDIS-04, REDIS-05 không đạt | 0, trừ hai bài đã chấp nhận | 2 trên 12: REDIS-04 và REDIS-05 (chấp nhận 23/12) | NFR-18 đến 20 |

Quan sát được không có chỉ số riêng vì "phát hiện" trong M6 đã đo nó. Dễ sửa là điều kiện của CI, không phải số để theo dõi.
NFR-06 và NFR-21 kiểm bằng một bài kiểm đạt hoặc không; NFR-17 và NFR-23 đo một lần ở lượt cuối.

**Cách tính M1:** 409 hết hàng, 401, 429 là hệ thống làm đúng nên không tính là lỗi. 503 khi từ chối đăng nhập là khách không vào
được nên **tính là lỗi**.

### 4.1 Phục hồi theo từng sự cố (M6)

- **Phát hiện:** từ lúc gây lỗi tới lúc cảnh báo bật.
- **Khách bị gián đoạn:** khoảng thời gian khách không dùng được dịch vụ.
- **Phục hồi:** tới lúc phần bị hỏng làm việc lại bình thường.

| Sự cố | Phát hiện | Khách bị gián đoạn | Phục hồi | Nguồn |
|---|---:|---:|---:|---|
| Mất 1 trong 2 backend | 14,3 s | 0 s | 35–45 s (13/12: 12,5 s) | Cảnh báo 22/12, còn lại 23/12 |
| Chỉ có 1 backend và backend đó chết (đối chứng) | – | 26,3 s | 12,2 s | 13/12 |
| MySQL dừng rồi bật lại | 9,4 s | Chưa đo | Sẵn sàng lại sau tối đa 2,8 s kể từ khi MySQL chạy | 22/12 |
| Mất hẳn MySQL chính, chuyển sang replica (làm tay) | Chưa đo | 75,5 s (15/12: 26 s) | 75,5 s: 15,6 s đưa replica lên làm bản chính, còn lại là khởi động lại API | 23/12 |
| Redis dừng | 9,2 s | 0 s, nhưng đăng xuất có thể không có hiệu lực | Circuit breaker đóng lại sau khoảng 15 s | Cảnh báo 22/12, còn lại 22/12 trên máy cá nhân |
| Quá tải tới 1000 user, rồi hạ về 300 | – | Chỉ đăng nhập bị từ chối | Hết lỗi trong 90 giây đo ngay sau đó, không khởi động lại | 23/12, Kaggle |

Số 23/12 đo trên bản đã gộp, Docker chỉ có 3 GB RAM và backend khởi động mất khoảng 43 giây.
Trên Kaggle, bản cuối khởi động trong 19–23 giây, lâu hơn baseline 3–5 giây. Phần lớn chênh lệch với 43 giây là do máy.

### 4.2 Uptime và những chỉ số tương tự: lấy cái nào

| Chỉ số | Kết luận | Lý do |
|---|---|---|
| Availability | **Lấy, là M1** | Thay cho "tỉ lệ lỗi 5xx": cùng dữ liệu, để cả hai là thừa |
| Uptime | **Lấy, đặt trên dashboard** | % thời gian có ít nhất một backend sẵn sàng. Không đặt ngưỡng: hệ thống chỉ bật khi đo và demo, Prometheus giữ 2 ngày, nên không có cơ sở để nói "99,9%" |
| Thời gian phục hồi (RTO), thời gian phát hiện | **Lấy, là M6** | Chứng minh trực tiếp nhân bản backend, circuit breaker và chuyển DB có tác dụng |
| Dữ liệu mất khi sự cố (RPO) | **Lấy, gộp vào M6** | Chỉ xảy ra khi mất database, nên đo cùng lúc với phục hồi |
| MTBF, MTTR | **Không lấy** | Là trung bình của nhiều sự cố thật trong thời gian dài. Lỗi do nhóm chủ động gây ra thì khoảng cách giữa hai lần không có ý nghĩa; M6 thay cho MTTR |

Uptime và availability khác nhau: tắt một trong hai backend thì uptime vẫn 100%, còn availability cho biết có request nào
bị lỗi trong lúc chuyển hay không.

## 5. Giám sát khi vận hành

M3 và M4 chỉ đo được bằng kịch bản tải, M7 bằng kịch bản kiểm thử. Khi vận hành chỉ theo dõi các dấu hiệu dưới đây.
Màn hình và cảnh báo dưới đây đã có trong `docker/monitoring/`.

### 5.1 Màn hình chính: 11 biểu đồ, xếp theo thuộc tính

| # | Thuộc tính | Biểu đồ | Nguồn (Prometheus) | Dấu hiệu xấu |
|---|---|---|---|---|
| 1 | Tất cả | Cảnh báo đang bật | `ALERTS{alertstate="firing"}` | Có dòng bất kỳ |
| 2 | Đúng dữ liệu | Số sai lệch khi đối soát | `store_data_mismatch` (mục 5.3) | Khác 0 |
| 3 | Đúng dữ liệu | Đơn tạo mới và đơn gửi lại mỗi phút | `store_orders_placed_total` | Đơn mới về 0 khi vẫn có khách |
| 4 | Sẵn sàng | Backend sẵn sàng, kèm uptime | `up`, `store_readiness` | Về 0; uptime dưới 100% |
| 5 | Sẵn sàng | Availability (M1) | `http_server_requests_seconds_count` | Dưới 99% |
| 6 | Sẵn sàng | Redis chạy dự phòng theo chức năng | `store_redis_fallback_total` | Trên 0 |
| 7 | Hiệu năng | p95 theo nhóm: xem, đặt hàng, đăng nhập (M2) | `http_server_requests_seconds_bucket` | Vượt ngưỡng M2 |
| 8 | Hiệu năng | Request/giây theo backend | `http_server_requests_seconds_count` | Lệch hẳn giữa hai backend |
| 9 | Hiệu năng | Kết nối DB: đang chờ, quá hạn | `hikaricp_connections_pending`, `_timeout_total` | Trên 0 kéo dài |
| 10 | Hiệu năng | CPU và heap (%) | `process_cpu_usage`, `jvm_memory_used_bytes` / `_max_bytes` | Trên 80% kéo dài |
| 11 | Bảo mật, sẵn sàng | Lỗi theo code | `store_api_errors_total` | `TOO_MANY_REQUESTS`, `INVALID_CREDENTIALS` tăng vọt: có người dò mật khẩu. 5xx tăng: hệ thống hỏng |

Công thức cho biểu đồ 4 và 5:

```promql
# Uptime: % thời gian có ít nhất một backend sẵn sàng. Mất hết backend thì tính là 0.
100 * avg_over_time((max(store_readiness{job="api"}) or 0 * max(up{job="api"}))[$__range:15s])

# Availability: % request không lỗi 5xx
100 * (1 - (sum(increase(http_server_requests_seconds_count{job="api",status=~"5..",uri!~"/actuator.*"}[$__range])) or vector(0))
         / sum(increase(http_server_requests_seconds_count{job="api",uri!~"/actuator.*"}[$__range])))
```

Hai công thức này đo từ phía backend, nên không thấy lúc Nginx chết hoặc request không tới được backend. Khi diễn tập sự cố,
lấy availability từ phía khách (Locust hoặc script kiểm).

### 5.2 Phần "Điều tra", mặc định thu gọn: 6 biểu đồ

Tỉ lệ trúng cache, p99 theo API, thời gian GC, bulkhead từ chối, transaction quá hạn, lần chạy job.
Thêm độ trễ replica khi bật L9.

### 5.3 Đối soát dữ liệu

Đúng dữ liệu đứng hạng 1, mà nếu kho lệch thì mọi biểu đồ khác vẫn xanh. `DataConsistencyJob` chạy mỗi 5 phút trên từng backend,
chỉ đọc, xuất `store_data_mismatch{check=...}`. Câu nào không chạy được thì **không có số**, không giữ số 0 cũ:

```sql
-- stock: tồn kho khác tổng biến động (BR-1)
SELECT COUNT(*) FROM products p WHERE p.stock_quantity <>
  (SELECT COALESCE(SUM(m.quantity_change), 0) FROM inventory_movements m WHERE m.product_id = p.id);
-- total: tổng tiền đơn khác tổng các món (BR-4)
SELECT COUNT(*) FROM orders o WHERE o.total_amount <>
  (SELECT COALESCE(SUM(i.unit_price * i.quantity), 0) FROM order_items i WHERE i.order_id = o.id);
-- restore: đơn còn hiệu lực chưa trừ đúng kho, hoặc đơn hủy hoàn kho thiếu hay thừa (BR-2, BR-6)
SELECT COUNT(*) FROM order_items i JOIN orders o ON o.id = i.order_id WHERE
  (SELECT COALESCE(SUM(m.quantity_change), 0) FROM inventory_movements m
   WHERE m.order_id = i.order_id AND m.product_id = i.product_id)
  <> CASE WHEN o.status = 'CANCELLED' THEN 0 ELSE -i.quantity END;
-- quota: số suất đã bán khác số suất trong các đơn (BR-7)
SELECT COUNT(*) FROM flash_sales s WHERE s.sold <>
  (SELECT COALESCE(SUM(c.quantity), 0) FROM flash_sale_orders c WHERE c.sale_id = s.id);
```

Đã thử trên H2 ngày 23/12: cả bốn cho 0 sau khi đặt và hủy đơn thật, và mỗi câu bắt đúng loại sai lệch được cố tình tạo ra.
Câu `restore` cần thiết vì hoàn kho hai lần làm tồn và lịch sử cùng tăng, câu `stock` không thấy. Chưa đo thời gian chạy trên
MySQL với nhiều dữ liệu; nếu chậm thì chỉ quét đơn trong 24 giờ gần nhất hoặc đọc từ replica.
Đơn trùng không đối soát được bằng SQL (khách có quyền mua hai lần giống nhau), nên vẫn kiểm bằng kịch bản `retry`.

### 5.4 Bảy cảnh báo và việc cần làm

| Cảnh báo | Điều kiện | Mức | Làm gì |
|---|---|---|---|
| Dữ liệu sai lệch | `store_data_mismatch > 0` | Nghiêm trọng | Tạm dừng bán SKU liên quan, đối chiếu lịch sử kho, sửa bằng API điều chỉnh kho |
| Backend mất liên lạc | `up == 0` trong 10 giây (đã có) | Nghiêm trọng | Xem log, khởi động lại backend đó; backend còn lại vẫn phục vụ |
| Backend chưa sẵn sàng | `store_readiness == 0` trong 5 giây (đã có) | Nghiêm trọng | Kiểm MySQL; mất hẳn thì chạy quy trình chuyển sang replica |
| Thu hồi token không có Redis | Dự phòng `token_revocation` tăng (đã có) | Nghiêm trọng | Bật lại Redis; nghi lộ token thì đổi `JWT_SECRET` |
| 5xx cao | Trên 1% trong 1 phút **và** ít nhất 1 request/giây | Cảnh báo | Xem biểu đồ 11 để biết code, dò log bằng mã tra cứu |
| Xem sản phẩm chậm | p95 trên 100 ms trong 5 phút, và ít nhất 1 request/giây | Cảnh báo | Xem CPU, kết nối DB, tỉ lệ trúng cache |
| Hết kết nối DB | Có request chờ kết nối liên tục 30 giây | Cảnh báo | Tìm transaction chạy lâu (`SHOW PROCESSLIST`) |

## 6. Chỗ còn hở

### 6.1 Yêu cầu chưa đạt hoặc chưa chứng minh được

| Yêu cầu | Tình trạng | Đề xuất |
|---|---|---|
| NFR-15 thông lượng một SKU | 35,3 so với 45 (23/12) | Vẫn dưới 45 thì hạ ngưỡng và ghi rõ là cái giá của "đúng dữ liệu", không sửa luồng đặt hàng lúc sắp nộp |
| NFR-23 chi phí giám sát | 6,9–7,5 điểm % so với 5 (23/12) | Chấp nhận: khoảng 4% CPU của backend, p95 không đổi |
| NFR-20 token khi Redis chết | REDIS-04, REDIS-05 | Đã chấp nhận 23/12, ghi vào hạn chế |
| Độ trễ của tìm kiếm, giỏ hàng, danh sách Flash Sale | **Kịch bản tải không gọi các API này**, nên M2 chưa nói gì về chúng | Nêu trong báo cáo. Không đổi tỉ lệ tải của `stress`, nếu không sẽ hết so sánh được với baseline |
| Container chạy quyền root, không giới hạn bộ nhớ (INFRA-02 trong sheet) | Chưa làm | Bước 6 của [kế hoạch](ke-hoach.md) |
| Danh sách đơn vẫn trả đủ món và địa chỉ (PERF-02.5 trong sheet) | Chưa làm | Bỏ khỏi phạm vi: NFR-12 đã đạt mà không cần |

### 6.2 Đặc tả khác với hệ thống: cần sửa đặc tả

Bảng dưới là các điểm chính. Nội dung sửa theo từng mục, sẵn để chép: [dac-ta-sua-doi.md](dac-ta-sua-doi.md).

| Đặc tả viết | Hệ thống làm | Vì sao giữ hệ thống |
|---|---|---|
| Trạng thái cuối là `DELIVERED` | `COMPLETED` | Đổi tên lúc này phải sửa database, API và giao diện |
| Khách hủy lại đơn đã hủy: 409 | 200, không hoàn kho thêm | Khách mất phản hồi rồi bấm lại không bị báo lỗi oan |
| `PUT` sản phẩm sửa cả tồn kho; có `PATCH .../stock` | `PUT` không sửa tồn, bắt buộc gửi `version`; tồn chỉ đổi qua điều chỉnh kho | Tránh ghi đè số hàng vừa bán |
| Không có Flash Sale, tự hủy đơn, giới hạn mỗi khách, đăng xuất | Đã có | Bổ sung FR-07, FR-11, FR-12, BR-7, BR-9 vào đặc tả |

### 6.3 Nhóm cần quyết định

1. ~~Chốt ngưỡng ghi "Đề xuất": NFR-07, 09, 10, 13, 16, 22, 23.~~ Đã chốt 23/12.
2. ~~Khi Redis chết: ưu tiên sẵn sàng như hiện nay, hay làm B3.~~ Chốt 23/12: tạm giữ như hiện nay, ghi vào hạn chế.
3. NFR-15: giữ 45 đơn/giây hay hạ theo lần đo cuối.
