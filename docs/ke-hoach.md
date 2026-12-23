# Kế hoạch chốt Phase 2

Lập ngày 23/12/2026, trên `main` tại `fb08688` và nhánh `fix/purchase-limits-client-ip`. Đây là kế hoạch duy nhất;
mục 5 cũ của [so-do-va-ke-hoach.md](so-do-va-ke-hoach.md) đã chuyển vào đây. Mã NFR, M1–M7 nằm ở
[yeu-cau-va-chi-so.md](yeu-cau-va-chi-so.md), mã kiểm thử ở [kich-ban-kiem-thu.md](kich-ban-kiem-thu.md).

## 1. Nguyên tắc

1. Chỉ thêm pattern hoặc dịch vụ khi nó sửa một chỗ hở đã nêu, hoặc cần để chứng minh một yêu cầu.
2. Đúng dữ liệu đứng trước mọi thứ: **không đổi thứ tự khóa, cách trừ kho và ranh giới transaction** của luồng đặt hàng.
3. Mỗi bước một nhánh, một PR. Xong khi test cũ vẫn xanh, có test mới cho phần mới,
   tài liệu và worklog đã cập nhật.
4. Phần Cloudflare **tắt theo mặc định**. Không có khóa thì hệ thống chạy như hiện nay, nên CI và đo tải không bị ảnh hưởng.
5. Mọi thay đổi trong `src/main` phải vào trước bước 11. Đo xong mà còn sửa thì phải đo lại.

## 2. Tổng quan các bước

| Bước | Việc | Thuộc tính | Cỡ | Người (đề xuất) | Mã cũ |
|---|---|---|---|---|---|
| **Giai đoạn 0: chốt nền** | | | | | |
| 1 | Merge giới hạn mua hàng, IP thật, tài liệu yêu cầu | Đúng dữ liệu, bảo mật | Nhỏ | Hiếu | A2, A3 |
| 2 | Chốt các quyết định ở mục 5 | – | Nhỏ | Cả nhóm | A0 |
| **Giai đoạn 1: dễ mở rộng** | | | | | |
| 3 | Gom tính giá về một chỗ | Dễ mở rộng | Nhỏ | Hiếu | ARCH-02 |
| 4 | Tách tìm đơn khỏi `OrderService` | Dễ sửa | Nhỏ | Hiếu | ARCH-02 |
| **Giai đoạn 2: deploy** | | | | | |
| 5 | Web và API chung một cổng Nginx; đóng cổng MySQL, Redis | Bảo mật | Vừa | Hiếu | Mới |
| 6 | Container không chạy root, giới hạn bộ nhớ; header bảo mật | Bảo mật, sẵn sàng | Nhỏ | Hiếu | INFRA-02 |
| **Giai đoạn 3: Cloudflare** | | | | | |
| 7 | Turnstile (xác minh người thật) ở đăng ký, đăng nhập | Bảo mật | Vừa | Hiếu | Mới |
| 8 | Cloudflare Tunnel: HTTPS, không mở cổng nào ra ngoài | Bảo mật | Vừa | Hiếu | Mới |
| **Giai đoạn 4: việc còn lại** | | | | | |
| 9a | Cache danh sách Flash Sale | Hiệu năng | Nhỏ | Duy | B1 |
| 9b | Rút gọn số đo, job đối soát dữ liệu, màn hình và cảnh báo mới | Theo dõi, đúng dữ liệu | Vừa | Sơn | B2 |
| 9c | ~~Thu hồi token không phụ thuộc Redis~~ Tạm không làm, ghi vào hạn chế (mục 5, câu 2) | Bảo mật | Vừa | – | B3 |
| **Giai đoạn 5: chứng minh** | | | | | |
| 10 | Ngừng thêm tính năng, chạy kiểm thử và diễn tập sự cố trên Docker | Tất cả | Vừa | Hiếu, Sơn | A4 |
| 11 | Đo tải bản cuối, so với baseline | Hiệu năng | Vừa | Hiếu | A5 |
| 12 | README, đặc tả, sheet tiến độ, ADR, báo cáo | – | Vừa | Duy | A6 |

**Đã xong trước đó:** A1 (mất MySQL thì báo lỗi nhanh, PR #24) và kịch bản `stress_1000` (PR #25).

**Tiến độ (23/12):**

| Bước | Tình trạng |
|---|---|
| 1 | Xong, PR #26 |
| 2 | Đã chốt bộ chỉ số. Các câu còn lại chờ nhóm, tạm làm theo cột "Đề xuất" ở mục 5 |
| 3, 4 | Xong, PR #27 |
| 5, 6 | Xong, PR #28 |
| 7 | Xong, PR #29. Đăng nhập và đăng ký đã thử với khóa thật |
| 8 | Chạy được bằng Quick Tunnel: CF-01, 03, 04 đạt, CF-02 đạt một phần. CF-05 không đạt với Quick Tunnel, cần tên miền |
| 9a | Xong code, PR #31 |
| 9b | Xong, PR #32. CPU tăng 6,9–7,5 điểm %, ngưỡng 5 |
| 9c | Tạm không làm (chốt 23/12) |
| 10 | Đã diễn tập trên Docker; còn UI-07 trên điện thoại. Phục hồi backend và chuyển replica chưa đạt 30 giây |
| 11 | Xong: M1–M5 bản cuối và ba lượt so 11 mốc. Còn chốt ngưỡng M4 (mục 5, câu 3) |
| 12 | Có ADR Flash Sale, ADR Cloudflare (gồm thời gian gọi siteverify) và nội dung sửa đặc tả. README và tài liệu viết lại xong (PR #35). Còn chép vào file đặc tả, sheet tiến độ, báo cáo |

Tổng kết, việc còn lại và lưu ý khi demo: [worklog 23/12](../worklogs/2026-12-23_hieunh_docs_phase2-status-summary.md).

**Phụ thuộc:** 1 trước tất cả. 3 trước 4 (cùng file). 5 trước 6, 7, 8. 9a, 9b, 9c độc lập, làm song song với giai đoạn 1–3 được.

**Nếu thiếu thời gian**, bỏ theo thứ tự: 9a, 8 (9c đã tạm bỏ). Việc bị bỏ thì ghi vào "hạn chế đã biết" của báo cáo.
Không bỏ bước 1, 5, 10, 11, 12.

## 3. Chi tiết từng bước

### Bước 1. Merge phần đã làm xong

- Commit tài liệu, mở PR cho nhánh `fix/purchase-limits-client-ip`, đợi CI (`test`, `mysql`) xanh rồi merge.
- **Báo trước cho nhóm:** tự hủy đơn quá hạn sẽ bật mặc định trong Compose. Lần chạy đầu, mọi đơn PENDING cũ hơn 30 phút bị hủy
  và hoàn kho.
- **Xong khi:** `main` có đủ giới hạn 10 đơn chờ, 5 suất Flash Sale, 50 loại trong giỏ; CI của `main` xanh.

### Bước 3. Gom tính giá về một chỗ

**Vấn đề:** giá Flash Sale được áp riêng ở `CartService.priced` và `OrderService.placeLocked`. Thêm một loại giảm giá phải sửa cả hai,
sót một chỗ thì giỏ hàng và đơn hiện hai giá khác nhau.

- Thêm một thành phần tính giá trong tầng application: nhận sản phẩm, số lượng và chương trình đang chạy, trả về đơn giá.
- Giỏ hàng và đặt hàng cùng gọi nó. Khác biệt có chủ ý phải giữ: đặt hàng đọc lại chương trình **sau khi đã khóa kho**, còn giỏ hàng
  chỉ đọc để hiển thị.
- Chưa làm Strategy: hiện chỉ có một loại giảm giá. Khi có loại thứ hai thì tách ở đúng chỗ này.
- **Xong khi:** test Flash Sale, giỏ hàng và đặt hàng đồng thời xanh mà không sửa kết quả mong đợi; có test cho thấy giỏ hàng và đơn
  cho cùng giá; việc tính giá chỉ còn ở một class.

### Bước 4. Tách tìm đơn khỏi `OrderService`

- Chuyển `searchMine`, `searchAll`, `getMineById`, `getAdminById` sang một service chỉ đọc; hai controller gọi service mới.
- API, câu truy vấn và quyền xem đơn giữ nguyên.
- **Xong khi:** `OrderService` chỉ còn việc đặt đơn; test số câu truy vấn (`OrderSearchQueryCountTest`) và test quyền xem đơn xanh.

### Bước 5. Một cổng duy nhất

**Hiện trạng:** Nginx chỉ phục vụ API; web phải chạy riêng bằng Vite; MySQL (3309), replica (3310) và Redis (6379, không mật khẩu)
mở cổng trên `127.0.0.1`.

| Cổng trên máy chủ | Bây giờ | Sau bước 5 |
|---|---|---|
| Nginx 18081 | API | **Web và API** |
| MySQL 3309, replica 3310, Redis 6379 | Mở (localhost) | Đóng |
| Grafana 3000, Prometheus 9090 | Mở (localhost) khi bật giám sát | Giữ, chỉ localhost |

- Build web trong Docker rồi đưa file tĩnh vào image Nginx. `/api/` chuyển tới backend, `/actuator/` vẫn trả 404, còn lại là web.
- `index.html` không cho cache; file có mã băm trong tên thì cache dài. Bật nén gzip.
- Bỏ `ports` của MySQL, Redis, replica. Thêm `compose.dev.yaml` mở lại các cổng đó trên `127.0.0.1` cho ai cần Workbench.
- Sửa theo: README (phần Workbench), `.env.example`, `ci.yml` (`MYSQL_HOST_PORT`), `verify_db_timeouts.py`.
- **Xong khi:** `docker compose ps` chỉ hiện một cổng 18081; mở `http://127.0.0.1:18081` mua được hàng từ đầu tới cuối; CI `mysql` xanh.

### Bước 6. Làm chắc container và Nginx

- `Dockerfile`: chạy bằng người dùng thường, giới hạn heap theo phần trăm bộ nhớ của container. Compose: đặt giới hạn bộ nhớ cho từng
  service. Không đổi số luồng hay bộ nhớ của lượt đo Kaggle, vì lượt đó chạy file jar trực tiếp.
- Header cho mọi phản hồi: `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, chặn nhúng khung; ẩn phiên bản Nginx.
- CSP phải cho phép `https://challenges.cloudflare.com` ở `script-src` và `frame-src` để Turnstile chạy được.
- **Kiểm chứ chưa sửa:** `http_503` trong `proxy_next_upstream`. Mã nguồn Nginx 1.27 cho thấy 503 của request POST và PATCH không bị tính là backend
  hỏng, mà các API trả 503 ở đây là đăng nhập, đặt hàng và đổi trạng thái đơn. Vì vậy giữ cấu hình; xác nhận bằng bài LB-01 ở bước 10.
- **Xong khi:** `whoami` trong container backend không phải `root`; đủ header; trang web không báo lỗi CSP trong console.

### Bước 7. Turnstile: xác minh người thật

**Chặn được gì:** bot dò mật khẩu đổi IP liên tục để né giới hạn 20 lần/phút, và bot tạo hàng loạt tài khoản để né giới hạn
5 suất Flash Sale mỗi khách.

**Luồng:**

```mermaid
sequenceDiagram
    participant K as Trình duyệt
    participant C as Cloudflare
    participant N as Nginx
    participant B as Backend
    K->>C: Widget kiểm tra người thật
    C-->>K: Mã xác minh (dùng 1 lần, hạn 5 phút)
    K->>N: Đăng nhập, kèm header X-Turnstile-Token
    N->>B: Chuyển tiếp
    B->>B: Giới hạn tần suất theo IP
    B->>C: Gọi siteverify với khóa bí mật
    C-->>B: Hợp lệ hay không
    B->>B: Hợp lệ mới băm mật khẩu (BCrypt)
    B-->>K: Token đăng nhập, hoặc 403 HUMAN_CHECK_FAILED
```

**Backend**

- Một filter đứng sau `AuthRateLimitFilter`, áp cho `POST /api/auth/login` và `/register`. Không sửa `AuthService`: đây cũng là bằng chứng
  cho khả năng thêm component mà không đụng nghiệp vụ.
- Kiểm ở server là bắt buộc. Chỉ gắn widget lên web thì bot gọi thẳng API là qua.
- Đối chiếu cả `action` (đăng nhập hay đăng ký) và `hostname`, không chỉ `success`. Từ chối mã dài hơn 2048 ký tự mà không cần hỏi Cloudflare.
- Chờ Cloudflare tối đa 2 giây, và không giữ kết nối database trong lúc chờ.
- So đường dẫn **đã giải mã**: `/api/auth/logi%6e` cũng là API đăng nhập. Giới hạn đăng nhập từng bị né bằng cách này, sửa cùng bước.
- Biến môi trường: `TURNSTILE_SECRET_KEY` (trống là tắt), `TURNSTILE_HOSTNAMES`, và `TURNSTILE_SITE_KEY` cho web (đọc lúc chạy, không cần build lại). Chỉ có một trong hai khóa
  thì không khởi động.

**Khi không gọi được Cloudflare** (đề xuất, xem mục 5):

| API | Xử lý | Lý do |
|---|---|---|
| Đăng nhập | Cho qua, tăng số đo để cảnh báo | Sẵn sàng đứng trên bảo mật; vẫn còn giới hạn theo IP |
| Đăng ký | 503, mời thử lại | Tạm không có khách mới vẫn hơn để bot tạo tài khoản hàng loạt |

**Web:** hiện widget trong form đăng ký và đăng nhập; mỗi lần gửi thất bại phải lấy mã mới vì mã chỉ dùng một lần; khi script của Cloudflare
không tải được thì báo rõ, không để nút bấm chết.

**Không đặt ở:** đặt hàng (đã cần tài khoản và đã giới hạn theo khách; thêm bước này làm chậm lúc mua Flash Sale) và đổi mật khẩu
(đã cần token và đã giới hạn tần suất).

**Kiểm thử:** test tự động dùng server giả, không gọi Internet. Chạy tay dùng khóa thử công khai của Cloudflare, chạy được trên `localhost`.

| Mã | Bài kiểm | Mong đợi |
|---|---|---|
| TURN-01 | Gọi thẳng API đăng nhập, không có mã | 403, không băm mật khẩu |
| TURN-02 | Mã hợp lệ | Đăng nhập bình thường |
| TURN-03 | Mã sai, hết hạn hoặc đã dùng | 403; web tự lấy mã mới, gửi lại được |
| TURN-04 | Mã của form đăng ký dùng cho đăng nhập, hoặc từ tên miền khác | 403 |
| TURN-05 | Cloudflare không trả lời | Đăng nhập được sau tối đa khoảng 2 giây; đăng ký 503 |
| TURN-06 | Không đặt khóa | Toàn bộ test cũ và kịch bản tải chạy như trước |

**Xong khi:** TURN-01 đến 06 đạt. Thêm yêu cầu tương ứng vào `yeu-cau-va-chi-so.md` và tính vào M7.

### Bước 8. Cloudflare Tunnel: cho Internet vào mà không mở cổng

`cloudflared` chạy trong Compose và tự kết nối **ra** Cloudflare, nên máy chủ không cần mở cổng vào nào.

```mermaid
flowchart LR
    K[Khách] -->|HTTPS| CF[Cloudflare<br/>chống DDoS, WAF, giới hạn tần suất]
    CF -.->|đường hầm do cloudflared mở ra ngoài| T
    subgraph M[Máy chủ: không mở cổng vào]
        T[cloudflared] --> N[Nginx<br/>web, chia tải]
        N --> A1[api-1]
        N --> A2[api-2]
        A1 --> D[(MySQL, Redis)]
        A2 --> D
    end
```

- File riêng `compose.cloudflare.yaml`. Không bật thì hệ thống chạy như cũ ở cổng 18081 trên localhost.
- **IP thật của khách, điểm dễ sai nhất:** qua đường hầm, Nginx thấy mọi khách đến từ `cloudflared`, nên cả cửa hàng sẽ dùng chung hạn mức
  20 lần/phút. Nginx cần một cổng nội bộ riêng cho đường hầm, lấy IP từ `CF-Connecting-IP`. Cổng 18081 vẫn dùng địa chỉ kết nối và
  không tin header đó, nếu không thì ai cũng giả được IP.
- Mã đường hầm (`CLOUDFLARE_TUNNEL_TOKEN`) nằm trong `.env`, không commit.

| | Có tên miền trên Cloudflare | Không có tên miền (Quick Tunnel) |
|---|---|---|
| Địa chỉ | Cố định | Ngẫu nhiên, đổi mỗi lần chạy |
| HTTPS | Có | Có |
| WAF, giới hạn tần suất ở biên | Có | Không tự cấu hình được |
| Turnstile với khóa thật | Được | Địa chỉ đổi mỗi lần nên khó khai báo |
| Giới hạn | Theo gói Free | 200 request đồng thời, không cam kết uptime |
| Máy chủ ngủ hoặc mất mạng lâu | Địa chỉ giữ nguyên | Mất địa chỉ, phải tạo đường hầm mới (đã gặp 23/12) |
| Dùng cho | Bản nộp, demo cho người ngoài | Thử nhanh, demo ngắn |

**Cấu hình trên trang Cloudflare (gói Free):** luôn chuyển sang HTTPS; WAF với bộ luật miễn phí; một luật giới hạn tần suất (gói Free chỉ có
một, đếm theo IP trong 10 giây) cho đường dẫn `/api/`. Mức đề xuất 100 request/10 giây mỗi IP; phải thử với trang web thật, và lưu ý
cả lớp học có thể dùng chung một IP.
Không bật Managed Challenge cho toàn trang: request API không hiện được trang xác minh nên web sẽ hỏng.

| Mã | Bài kiểm | Mong đợi |
|---|---|---|
| CF-01 | Mở web qua địa chỉ Cloudflare, mua hàng từ đầu tới cuối | Chạy, có HTTPS |
| CF-02 | Hai mạng khác nhau, một bên đăng nhập sai quá 20 lần | Chỉ bên đó bị 429 |
| CF-03 | Gửi `CF-Connecting-IP` giả vào cổng 18081 | Không né được giới hạn |
| CF-04 | Từ máy khác, thử mọi cổng của máy chủ | Không vào được cổng nào của hệ thống |
| CF-05 | Tắt `cloudflared` rồi bật lại | Bản localhost không gián đoạn; địa chỉ ngoài tự nối lại |

**Xong khi:** CF-01 đến 05 đạt.

**Đánh đổi phải ghi vào báo cáo:** Cloudflare giải mã HTTPS nên về kỹ thuật nhìn thấy được nội dung, kể cả mật khẩu; và Cloudflare trở thành một
điểm phụ thuộc mới cho khách từ ngoài.

### Bước 9. Việc còn lại, làm song song

| Bước | Làm gì | Xong khi |
|---|---|---|
| 9a | Cache danh sách Flash Sale 5 giây (Caffeine, riêng từng backend). Giỏ hàng và đặt hàng **vẫn đọc thẳng database**. Tạo, dừng chương trình hoặc hủy đơn thì backend đó làm mới ngay, backend kia trễ tối đa 5 giây | Trình duyệt hỏi lại 15 giây/lần không còn đọc database mỗi lần; giá lúc đặt vẫn đúng |
| 9b | Rút số đo theo mục 4 của `so-do-va-ke-hoach.md`; màn hình, job đối soát và cảnh báo theo mục 5 của `yeu-cau-va-chi-so.md`; đếm cả lỗi 500 ngoài dự kiến; thêm số đo Turnstile nếu bước 7 xong | Cố tình làm lệch kho thì cảnh báo bật; chi phí CPU đo lại ở bước 11 |
| 9c | Tạm không làm. Nếu làm lại: lưu việc thu hồi token vào database (migration V7) | REDIS-04 và REDIS-05 đạt |

Migration dùng số V7. Ai cần thêm migration khác thì báo nhau trước để không trùng số.

### Bước 10. Kiểm thử và diễn tập trên Docker

- Từ đây không thêm tính năng, chỉ sửa lỗi. Chạy các mục 1–7 của `kich-ban-kiem-thu.md`, cộng TURN và CF.
- Điền lại bảng phục hồi (mục 4.1 của `yeu-cau-va-chi-so.md`) và chạy UI-07 trên màn hình điện thoại.
- Thêm **LB-01**: gửi dồn dập đăng nhập cho tới khi backend trả 503, đồng thời xem sản phẩm. Mong đợi: xem sản phẩm không lỗi, log Nginx
  không báo ngắt backend. Nếu sai thì bỏ `http_503` khỏi `proxy_next_upstream`.
- Kiểm chuyển sang backend còn lại sau khi tạo lại container: Nginx giữ địa chỉ cũ của container nên có thể phải nạp lại cấu hình.
- **Xong khi:** không còn dòng "Chưa chạy"; lỗ hổng nào chấp nhận thì có lý do.

### Bước 11. Đo tải và so sánh

- Các lượt và quy tắc: mục 6 của [so-do-va-ke-hoach.md](so-do-va-ke-hoach.md). Mỗi lượt một session Kaggle, do Hiếu chạy.
- **Đo thẳng vào backend, Turnstile tắt, không qua Cloudflare.** Nếu không thì Turnstile chặn Locust, và kết quả không so được với baseline.
- Riêng Turnstile: báo cáo ghi thời gian một lần gọi siteverify, đo riêng ở môi trường demo.
- **Xong khi:** bảng trước/sau từ baseline có đủ M1–M5.

### Bước 12. Tài liệu

- README: cách chạy bản một cổng, bản dev, bản có Cloudflare. Đặc tả: sửa các điểm lệch ở mục 6.2 của `yeu-cau-va-chi-so.md`.
- ADR ngắn cho Flash Sale và cho Cloudflare (vì sao chọn, đánh đổi, xử lý khi mất kết nối).
- Báo cáo: tách rõ pattern nào phục vụ dễ mở rộng, bảo mật, hiệu năng, sẵn sàng. Hạn chế đã biết: một Nginx, chuyển database làm tay,
  gắn với MySQL, bản trên localhost không có HTTPS, và **đăng xuất hoặc đổi mật khẩu có thể không có hiệu lực khi Redis chết**: ai đã lấy được
  token thì còn dùng được tối đa 15 phút. Lý do chấp nhận: sẵn sàng xếp trên bảo mật, web đã xóa token khỏi trình duyệt khi đăng xuất, và
  cảnh báo bật khi Redis chết.

## 4. Hiếu cần tự làm

Các việc này cần tài khoản hoặc khóa bí mật của bạn. Khóa chỉ dán vào `.env`, không gửi qua chat và không commit.

| Cần cho | Việc |
|---|---|
| Bước 5 trở đi | Bật Docker Desktop trên máy |
| Bước 7 | Tạo tài khoản Cloudflare, tạo widget Turnstile kiểu Managed. Muốn thử khóa thật trên máy thì thêm `localhost` vào một widget riêng cho dev. **Chưa có cũng làm được bước 7** bằng khóa thử |
| Bước 8 | Nếu có tên miền: chuyển DNS về Cloudflare, tạo đường hầm, lấy mã |
| Bước 11 | Chạy các lượt đo trên Kaggle |

## 5. Quyết định cần chốt

| # | Câu hỏi | Đề xuất | Cần trước |
|---|---|---|---|
| 1 | Ngưỡng M1–M7 và NFR ghi "Đề xuất" | **Đã chốt 23/12 (Hiếu):** dùng đúng bộ chỉ số trong `yeu-cau-va-chi-so.md`, không thêm bộ khác. Riêng ngưỡng M4 xem câu 3 | Xong |
| 2 | Redis chết: chấp nhận token cũ sống tối đa 15 phút, hay làm 9c | **Đã chốt 23/12 (Hiếu):** tạm chấp nhận, ghi vào hạn chế đã biết | Xong |
| 3 | Thông lượng một SKU: giữ 45 đơn/giây hay hạ | Đo xong mới quyết | Bước 11 |
| 4 | Cloudflare không trả lời thì đăng nhập có cho qua không | Đăng nhập cho qua, đăng ký thì không | Bước 7 |
| 5 | Có tên miền không | Có thì dùng; không thì demo bằng Quick Tunnel và ghi vào hạn chế | Bước 8 |

## 6. Không làm trong Phase 2

| Việc | Lý do |
|---|---|
| Strategy cho giá, sự kiện "đã đặt đơn", interface cho từng service | Chưa có loại giảm giá thứ hai, chưa có việc nào chạy sau khi đặt đơn, mỗi service chỉ có một cách cài đặt |
| Hàng đợi đặt hàng | Tải mục tiêu chưa cần; đổi cả luồng quan trọng nhất |
| Refresh token, chống cache stampede | Chưa có số đo cho thấy cần |
| Tự động chuyển database, Nginx dự phòng | Quá quy mô một cửa hàng trên một máy; đã có quy trình làm tay |
| Tách mạng Docker, mật khẩu Redis | Sau bước 5 không cổng nào mở ra ngoài. Xem lại nếu chạy trên máy dùng chung |

## 7. Nguồn về Cloudflare (đọc ngày 23/12/2026)

- [Kiểm mã Turnstile ở server](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/): hạn 5 phút, dùng một lần, tối đa 2048 ký tự.
- [Khóa thử](https://developers.cloudflare.com/turnstile/troubleshooting/testing/) và [CSP cho Turnstile](https://developers.cloudflare.com/turnstile/reference/content-security-policy/).
- [Khai báo tên miền cho widget](https://developers.cloudflare.com/turnstile/additional-configuration/hostname-management/) và [gói Free](https://developers.cloudflare.com/turnstile/plans/): tối đa 20 widget.
- [Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/): 200 request đồng thời, chỉ để thử.
- [Tunnel sau tường lửa](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/tunnel-with-firewall/): chỉ cần cho đi ra cổng 7844.
- [Giới hạn tần suất](https://developers.cloudflare.com/waf/rate-limiting-rules/): gói Free có một luật, chu kỳ 10 giây.
