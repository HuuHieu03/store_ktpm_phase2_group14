# Tài khoản

## 1. Kiến trúc

```mermaid
flowchart LR
    K["Trình duyệt"] --> N["Nginx"]
    N --> R["Giới hạn 20 lần/phút<br/>AuthRateLimitFilter"]
    R --> H["Xác minh người thật<br/>HumanCheckFilter"]
    H --> J["JWT"]
    J --> C["Controller"] --> S["AuthService<br/>PasswordChangeService"]
    S --> B["BCrypt<br/>tối đa 3 lượt cùng lúc"]
    S --> D[("MySQL")]
    R -. "đếm số lần" .-> RD[("Redis")]
    J -. "token đã thu hồi?" .-> RD
    H -. "siteverify" .-> CF["Cloudflare Turnstile"]
```

- Giới hạn tần suất và Turnstile chạy trước BCrypt, nên request bị chặn không tốn CPU băm mật khẩu.
- Giới hạn áp cho đăng nhập, đăng ký và đổi mật khẩu, đếm riêng từng API.
- Turnstile chỉ áp cho đăng nhập và đăng ký, và tắt khi không đặt khóa.
- Bộ đếm và danh sách thu hồi nằm trong Redis, nên 2 backend dùng chung.

## 2. Vấn đề và giải pháp

| Vấn đề trước cải tiến | Giải pháp | Pattern / tactic |
|---|---|---|
| VĐ-02: đăng nhập dồn dập, BCrypt chiếm CPU, kéo chậm mua hàng | Tối đa 3 lượt BCrypt cùng lúc trên mỗi backend; chờ quá 2 giây thì trả 503 | Bulkhead |
| VĐ-14: JWT sống 24 giờ, không thu hồi được | Token sống 15 phút; đăng xuất hoặc đổi mật khẩu thì thu hồi qua Redis | Revoke access |
| VĐ-15: dò mật khẩu không giới hạn | 20 lần/phút cho mỗi IP và API, quá thì trả 429 | Throttling |
| VĐ-16: khóa ký JWT có giá trị mặc định | Compose và profile `mysql` không khởi động nếu thiếu `JWT_SECRET` | Bắt buộc cấu hình khóa bí mật |
| VĐ-27: đổi `X-Forwarded-For` là né được giới hạn | Lấy IP từ `X-Real-IP` do Nginx ghi đè | Chỉ tin dữ liệu từ proxy của mình |
| VĐ-28: viết `/api/auth/logi%6e` là né được giới hạn | So đường dẫn đã giải mã | Chuẩn hóa đầu vào trước khi kiểm |
| VĐ-29: bot đổi IP liên tục | Turnstile ở đăng nhập và đăng ký | Xác minh người thật |

**Phương án đã loại**

| Phương án | Lý do loại |
|---|---|
| Bulkhead 2 lượt | Đã đo: lỗi 2,24% ở 500 user, trong khi 3 lượt là 0% |
| Lưu `token_version` trong database, cache 30 giây | Token đã thu hồi còn dùng được tới 30 giây; dùng Redis thì có hiệu lực ngay |
| Refresh token | Chưa có số đo cho thấy cần |
| Turnstile ở bước đặt hàng | Đã cần tài khoản và có giới hạn theo khách; thêm bước này làm chậm lúc mua Flash Sale |

## 3. Trade-off

| Được | Mất |
|---|---|
| Mua hàng không bị đăng nhập kéo chậm | Lúc quá tải, đăng nhập chậm hơn hoặc nhận 503 |
| Thu hồi được token | Mỗi request có token phải hỏi thêm Redis |
| Redis chết vẫn dùng được hệ thống | Token đã đăng xuất còn dùng được tối đa 15 phút |
| Cloudflare chết vẫn đăng nhập được | Lúc đó chỉ còn giới hạn theo IP; đăng ký tạm ngừng (503) |

## 4. Kết quả trước và sau

**Tác dụng của bulkhead.** Kaggle, 500 user, hai phiên bản liền nhau:

| | Trước (`c152e56`) | Sau (`88c1262`) |
|---|---:|---:|
| p50 toàn hệ thống | 150 ms | 6 ms |
| p95 toàn hệ thống | 650 ms | 1.100 ms |

p95 toàn hệ thống tăng vì các lượt đăng nhập phải xếp hàng.

**p95 của đăng nhập.** Kaggle, [16/11](../../performance/results/20261116T145327Z/REPORT.md) (`60864d7`) so với
[10/12](../../performance/results/20261210T032612Z/REPORT.md) (`68f47bc`), ngưỡng 500 ms:

| Số user | Trước | Sau | Trạng thái |
|---:|---:|---:|---|
| 300 (tải chuẩn) | 300 ms | 240 ms | Đạt |
| 400 | 540 ms | 410 ms | Đạt |
| 500 | 1.200 ms | 1.900 ms, lỗi 11/2.012 lượt | Chưa đạt |

**Bản cuối, đo 23/12** (so với baseline đo lại cùng ngày): 360 → 440 ms ở 300 user, 630 → 2.100 ms ở 400 user,
1.300 → 2.200 ms ở 500 user. Đăng nhập chậm hơn trước và là chỗ giới hạn sức chứa của cả hệ thống ở 300 user. Chi tiết: [results.md, mục 2.1](../results.md#21-bản-cuối-2312).

**Bảo mật.** Các bài RATE và AUTH trong [kịch bản kiểm thử](../kich-ban-kiem-thu.md):

| Bài kiểm | Trước khi làm | Sau khi làm |
|---|---|---|
| 40 lần đăng nhập sai, mỗi lần đổi `X-Forwarded-For` | 0 lần bị chặn | 20 lần bị chặn |
| 24 lần đăng nhập sai qua `/api/auth/logi%6e` | 0 lần bị chặn | Bị chặn sau 20 lần |
| 30 lần đổi mật khẩu với mật khẩu cũ sai | 0 lần bị chặn | 10 lần bị chặn |
| Đăng xuất ở backend 1, dùng lại token ở backend 2 | Chưa có chức năng đăng xuất | 401 |
| Đăng nhập thiếu mã Turnstile (khi bật) | Không kiểm | 403 |

## 5. Hạn chế

- Đăng xuất lúc Redis chết không có hiệu lực (REDIS-04, REDIS-05). Đã chấp nhận ngày 23/12 và có cảnh báo.
- Redis chết thì mỗi backend tự đếm, nên giới hạn thực tế có thể lên 40 lần/phút.
- Bản H2 để phát triển vẫn dùng khóa JWT mặc định, không dùng để triển khai.
- Các lượt đo tải tắt Turnstile và giới hạn tần suất, nên chưa có số đo chi phí của hai phần này.

**Nguồn:** [multi-instance và Redis](../../worklogs/2026-12-08_dagoustic_arch_multi-instance-redis-cache.md),
[giới hạn mua và IP thật](../../worklogs/2026-12-23_hieunh_db_purchase-limits-client-ip.md),
[Turnstile](../../worklogs/2026-12-23_hieunh_infra_single-port-cloudflare.md),
[thử với khóa thật](../../worklogs/2026-12-23_hieunh_test_cloudflare-real-keys.md).
