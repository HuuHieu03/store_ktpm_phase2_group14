# Kaggle CPU — Benchmark & Đo tải Repository Nhóm

Cache sản phẩm dùng Caffeine trong bộ nhớ của một API instance. Cache danh sách
theo từ khóa, trang và kích thước; cache chi tiết theo ID. Mặc định mỗi vùng cache
có tối đa 1.000 mục và TTL 30 giây sau khi ghi; cấu hình bằng
`app.product-cache.maximum-size` và `app.product-cache.ttl` (ví dụ `30s`).
Khi sản phẩm hoặc tồn kho được ghi thành công, cache bị xóa sau commit; đọc trong
transaction và đọc có khóa đi thẳng tới DB. Mỗi instance có cache riêng, do đó
cấu hình này dành cho một instance và không đồng bộ giữa nhiều instance.

Đã có [Báo cáo tổng kết hiệu năng](REPORT.md) bao gồm:
1. **Pha 1 Baseline:** [Minh chứng Kaggle 21/10/2026](results/20261021T023505Z) cho commit `941ec24` (4 pha: 5, 10, 30, 60 users).
2. **Pha 2 Stress Ladder & Capacity Limit:** [Minh chứng Kaggle 16/11/2026](results/20261116T145327Z) cho commit `60864d7` (11 pha: 5 đến 500 users, tổng 82.048 requests, bão hòa 207.04 RPS, xác định điểm gãy độ trễ tại 300–400 users).
3. **Pha 2 Hotspot (TEST-00b):** [Minh chứng Kaggle 21/11/2026](results/20261121T153809Z) cho commit `462fecf` (10–200 user cùng đặt 1 SKU: trần ~48 đơn/giây, p95 290 ms → 4,3 s; toàn vẹn tồn kho OK cả 5 pha, oversell bán đúng 300/300). `api.log` đã che mật khẩu dev do Spring tự sinh.
4. **CONC-01.3, bị bác:** [Minh chứng Kaggle 22/11/2026](results/20261122T090451Z) cho commit `58af98f` (ghi đơn trước, trừ kho sau): deadlock InnoDB do khoá S của khoá ngoại `order_items → products`, 82–88% đơn trả 409, chỉ ~21–26 đơn/giây; toàn vẹn tồn kho vẫn OK. Đã revert ở `a75256d`; phân tích ở [ADR CONC-01](../worklogs/2026-11-22_sonha_db_adr-atomic-stock-update.md). `api.log` đã che mật khẩu dev và cắt 105.700 dòng deadlock lặp lại (có ghi chú trong file).
5. **CONC-01.5, sau cải tiến:** [Minh chứng Kaggle 22/11/2026](results/20261122T104048Z) cho commit `a75256d` (UPDATE nguyên tử, UPDATE trước khi ghi đơn): 0 deadlock, 0 lỗi, toàn vẹn OK, oversell 300/300, nhưng vẫn ~43–49 đơn/giây, **không cải thiện** so với `FOR UPDATE`. So sánh ở [REPORT.md, PHẦN 4](REPORT.md). `api.log` đã che mật khẩu dev.

Bộ runner/workload/report được thiết kế chạy trực tiếp trên Kaggle CPU Notebook: database `single_store_team`, sáu bảng, Flyway V1/V2, JAR `single-store`, API sản phẩm/đơn và admin bootstrap.

## Thực hiện

1. Chạy Maven verify và CI trước. Commit/push hoặc merge phiên bản cần đo, kiểm
   tra commit đó có performance/kaggle_run.py. Không benchmark code chưa commit.
2. Tạo Kaggle Python Notebook, Accelerator=None (CPU), bật Internet. Import
   `kaggle_load_test.ipynb`. Ở cell code đầu, đặt `REF` = SHA đã push và
   `SCENARIO` = `stress` | `stress_1000` | `hotspot` | `soak` | `retry` | `replication` | `read_replica` | `obs` | `obs_hotspot` | `db_wait` | `db_timeouts` | `milestones`.
3. Chạy clone/checkout, rồi runner. Để chạy đủ các pha, không đặt LOAD_SMOKE_ONLY.
   Nếu chỉ thử khả thi, đặt LOAD_SMOKE_ONLY=1 (chỉ chạy pha đầu); sau đó dùng session
   Kaggle mới cho lượt đo đầy đủ. Không chạy lại runner trên schema đã có dữ liệu.
4. Cài MySQL 8, Java 21 và Locust có thể mất vài phút. Nếu apt/pip/Internet bị
   chặn, giữ log lỗi; không đổi sang H2 rồi tuyên bố đã đo MySQL.
5. Tải ZIP ở `/kaggle/working/single_store_load_results.zip` từ Output.
   Review metadata, REPORT.md, summary.csv, *_stats.csv, *_failures.csv,
   *_exceptions.csv, *_stats_history.csv, *_report.html và api.log.

Runner chỉ cho chạy Linux/root trong /kaggle/working; MySQL/API nằm trong chính
session đó, không kết nối MySQL trên máy cá nhân. Không cần Docker trong Kaggle.
MySQL dùng schema mới; Flyway tạo V1/V2 và Hibernate validate. Credential ngẫu
nhiên chỉ dùng trong phiên; không xuất fixture có JWT/password vào minh chứng.
Runner build JAR với test skip để không trộn thời gian JUnit vào phép đo;
đây KHÔNG phải bằng chứng các test Java đã pass.

## Kịch bản

| Pha | Người dùng ảo | Thời gian |
|---|---:|---:|
| smoke | 5 | 60 giây |
| baseline | 10 | 120 giây |
| main | 30 | 300 giây |
| high | 60 | 300 giây, không tiếp tục khi main lỗi |

Mỗi user đợi ngẫu nhiên 1–3 giây giữa tác vụ, tăng tải 5 user/giây.
Trọng số: 60% danh sách sản phẩm, 15% detail, 10% login, 10% đơn của tôi, 5% tạo đơn.
Chuẩn bị tài khoản/sản phẩm riêng trước từng pha, không tính request chuẩn bị.
Không dùng tải ghi liên tục không nghỉ để suy ra kết quả tương đương kịch bản này.

## Kịch bản stress_1000 (tìm điểm gãy)

`SCENARIO = 'stress_1000'`: cùng workload và thời gian nghỉ như `stress`, chạy lần lượt 300, 400, 450, 500, 600, 700,
800, 900, 1000 user, mỗi mức 90 giây, rồi `recover_300` trên cùng tiến trình API.

- Mức nào lỗi từ 40% thì bỏ các mức cao hơn và chuyển thẳng sang `recover_300`.
- REPORT.md có bảng "Sức chứa": availability, p95 từng API, CPU máy, CPU Locust và mức user cao nhất còn đạt ngưỡng.
- CPU Locust gần 100% nghĩa là máy phát tải đã nghẽn (Locust chạy một tiến trình): không kết luận về hệ thống ở mức đó.
- API, MySQL và Locust chung 4 luồng CPU; ở 500 user CPU cả máy đã khoảng 91% (lượt 10/12). Điểm gãy đo được là của
  cấu hình này, không phải của hệ thống chạy trên máy riêng.

## Kịch bản hotspot (TEST-00b)

Chọn bằng `SCENARIO = 'hotspot'` trong notebook (biến môi trường `LOAD_SCENARIO`).
Mọi user dùng `locustfile_hotspot.py`: cùng đặt **một SKU** (quantity 1), không think time,
để đo tranh chấp khoá dòng sản phẩm khi đặt hàng (`SELECT … FOR UPDATE` trước CONC-01, `UPDATE` nguyên tử sau CONC-01). Mỗi pha admin tạo một SKU nóng mới.

| Pha | Users | Thời gian | Tồn kho SKU nóng | Mục đích |
|---|---:|---:|---:|---|
| hotspot_10 | 10 | 60 giây | 1.000.000 | Tranh chấp thấp |
| hotspot_50 | 50 | 60 giây | 1.000.000 | |
| hotspot_100 | 100 | 90 giây | 1.000.000 | |
| hotspot_200 | 200 | 90 giây | 1.000.000 | Tranh chấp cao |
| oversell_100 | 100 | 60 giây | 300 | Kiểm tra không bán vượt tồn |

Sau mỗi pha runner đọc MySQL và ghi vào `metadata.json` + `REPORT.md`:

- **Toàn vẹn tồn kho**: `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối,
  tồn cuối ≥ 0. Phải là `OK` ở mọi pha; `FAIL` là lỗi nghiệp vụ, không phải lỗi hiệu năng.
- **Tranh chấp khoá InnoDB**: chênh lệch `Innodb_row_lock_waits`, `Innodb_row_lock_time`,
  `lock_timeouts`, `lock_deadlocks` trong pha.
- `*_failures.csv` gom lỗi theo lý do: `out_of_stock` (kỳ vọng ở pha oversell),
  `lock_conflict` (409 CONCURRENT_CHANGE), `server_error …`; timeout giữ thông báo của Locust.
  Có request thất bại thì Locust trả exit code 1.

Mọi kịch bản (stress/hotspot/soak/retry) còn ghi `{pha}_resources.csv` mỗi 2 giây: CPU% và RSS của
API (java), mysqld, Locust và CPU toàn máy (CPU% một process có thể > 100% trên nhiều lõi).
Chưa có số liệu connection pool Hikari; cần actuator/metrics (OBS-01).

`SCENARIO = 'soak'` chạy workload 60/15/10/10/5 với 300 user trong 30 phút (`soak_300`).

`SCENARIO = 'retry'` (CONC-03): mỗi đơn gửi xong lại gửi lần 2 với cùng `Idempotency-Key`, giả lập client
timeout rồi gửi lại; 50 user mua chung 1 SKU. Pha `retry_nokey_50` không gửi header (mốc trước cải tiến,
giống `main`: kỳ vọng ~2 đơn/key), pha `retry_key_50` gửi header (kỳ vọng 1 đơn/key). REPORT.md có thêm
bảng "Gửi lại cùng Idempotency-Key". Từ CONC-03, `stress` và `hotspot` cũng gửi một key mới cho mỗi đơn.

`SCENARIO = 'milestones'`: so sánh từng cải tiến với nhau. Trong một session, build và đo lần lượt 11 mốc từ baseline
(`60864d7`) tới bản cuối, mỗi mốc một database trống: 400 user, 500 user, 50 người mua một SKU, trang đơn admin, danh sách
Flash Sale. Có Redis, một backend. Chạy thêm lượt thứ hai với `MILESTONE_ORDER=reverse` để loại ảnh hưởng của thứ tự.
Kết quả: `MILESTONES.md`.

`SCENARIO = 'obs'` và `'obs_hotspot'` (OBS-01, AC-14): chi phí của phần giám sát. Bốn pha xen kẽ tắt/bật số đo
trong cùng một phiên (ABAB: `obs_off_1`, `obs_on_1`, `obs_off_2`, `obs_on_2`; 200 user tải hỗn hợp, hoặc 100 user
mua chung 1 SKU với `obs_hotspot`). Trước mỗi pha runner khởi động lại API với `APP_METRICS_ENABLED=false|true`
(cùng JAR, cùng `JWT_SECRET`); pha `on` được runner hỏi `/actuator/prometheus` (cổng quản trị 8081) mỗi 5 s như
Prometheus, ghi `{pha}_metrics.csv`. Cuối phiên runner ghi `OBS_REPORT.md`: mỗi cặp off/on so p95, RPS và CPU API
với ngưỡng 5%. Chạy lại báo cáo: `python3 performance/obs_report.py <thư mục kết quả>`. Đặt `LOAD_SCRAPE_METRICS=1`
để hỏi số đo ở mọi pha của kịch bản khác.

`SCENARIO = 'db_wait'` (INFRA-01): request nên chờ mượn kết nối DB bao lâu trước khi bị từ chối. So Hikari
`connectionTimeout` 30 s (mặc định hiện tại), 3 s và 5 s khi mọi user mua chung 1 SKU: 100 user hai lượt đối xứng,
200 user một lượt, mỗi pha 60 s. Trước mỗi pha runner khởi động lại API với biến môi trường
`SPRING_DATASOURCE_HIKARI_CONNECTIONTIMEOUT`, không đổi code. Cuối phiên runner ghi `DB_WAIT_REPORT.md`: tỉ lệ 503,
đơn/giây, kho có đúng không, và giá trị được chọn theo quy tắc chốt trước khi đo. Số đo pool nằm ở `{pha}_metrics.csv`.

`SCENARIO = 'db_timeouts'` (INFRA-01, AC-6 và AC-7): so trước/sau khi giới hạn cả ba khoảng chờ MySQL. "Trước" là chờ
kết nối 30 s, không giới hạn mở kết nối và chờ trả lời, hạn ghi đơn 10 s; "sau" là giá trị mặc định trong `application.yml` và `application-mysql.yml`. Bốn pha
tải hỗn hợp 200 user và bốn pha 100 user mua chung 1 SKU, mỗi pha 60 s, thứ tự trước–sau–sau–trước. Cuối phiên runner
ghi `DB_TIMEOUTS_REPORT.md` kèm kết luận đạt/không đạt.
## Kịch bản replication (L9: MySQL master–slave + backup)

`SCENARIO = 'replication'`. Runner biến MySQL apt (cổng 3306) thành primary có binlog + GTID, rồi dựng thêm
một `mysqld` thứ hai trong chính session làm replica (cổng 3307, `super_read_only`, chép bất đồng bộ,
`SOURCE_AUTO_POSITION=1`). Replica được dựng **trước** khi tạo schema nên chép đủ database, user và mọi dòng.
API chỉ đọc/ghi primary, giống `compose.replication.yaml`.

| Pha | Users | Giây | Locustfile | Đo gì |
|---|---:|---:|---|---|
| repl_mixed_100 | 100 | 90 | `locustfile.py` (60/15/10/10/5) | Độ trễ replica, checksum mọi bảng primary = replica |
| repl_hotspot_100 | 100 | 60 | `locustfile_hotspot.py` | Độ trễ khi ghi dồn; toàn vẹn kho SKU nóng trên **cả hai** server |
| backup_off_30 | 30 | 60 | `locustfile.py` | Mốc p95 không backup |
| backup_on_30 | 30 | 60 | `locustfile.py` | Cùng tải, `mysqldump` chạy liên tục trên replica; sau pha thử khôi phục bản dump |
| failover_30 | 30 | 120 | `locustfile_failover.py` | Giây thứ 40 `kill -9` primary, nâng replica, restart API trỏ sang 3307: RTO, số đơn 201 bị mất (RPO), toàn vẹn kho |

- **Độ trễ:** runner ghi một mốc mới vào `repl_probe.heartbeat` trên primary mỗi 100 ms (nhớ lúc gửi), mỗi
  500 ms đọc mốc trên replica. Trễ = mốc cũ nhất replica chưa áp dụng đã chờ bao lâu; 0 = replica đã có mốc mới
  nhất → `{pha}_replication.csv`.
- **Khôi phục:** dump replica lúc không tải, nạp vào schema `restore_check` trên primary với
  `sql_log_bin=0` (không chép sang replica), so `CHECKSUM TABLE`, rồi xoá.
- **Nâng replica:** dừng nhận binlog (`STOP REPLICA IO_THREAD`), chờ replica áp dụng hết relay log đã nhận, rồi
  mới `RESET REPLICA ALL` và tắt `read_only`. `RESET` xoá relay log: lần chạy Kaggle đầu (commit `e388048`)
  reset ngay khi replica đang chậm khoảng 3 s nên mất 210 đơn đã trả 201. Runner ghi số giao dịch còn tồn đọng
  lúc nâng và thời gian áp dụng nốt.
- **Failover:** mỗi đơn 201 được ghi vào `failover_30_acks.tsv` (id, thời điểm). Ngay sau khi nâng, trước khi
  API mới ghi gì, runner chụp danh sách mã đơn trên replica rồi đếm các đơn API cũ đã trả 201 mà replica không có
  (đếm sau thì sai, vì primary mới cấp lại đúng các mã đã mất). Mã đơn trả 201 hai lần cũng được đếm riêng làm
  bằng chứng thứ hai. RTO tính tới đơn 201 đầu tiên của API mới. Chép bất đồng bộ nên số đơn mất vẫn có thể > 0
  (primary chết trước khi gửi binlog); đó là kết quả cần báo cáo. Log API sau failover ở
  `api_after_failover.log`, log replica ở `replica_mysqld.log`.
- `LOAD_SMOKE_ONLY=1` vẫn chạy **đủ 5 pha** nhưng ngắn (10 user, 25 s; failover 45 s, kill ở giây 15) để thử
  khả thi cả bước failover.
- Giới hạn: hai `mysqld`, API và Locust chung một máy Kaggle; độ trễ và RTO chỉ cho xu hướng, không phải số của
  hai máy thật nối mạng. Failover làm tay bằng script (không tự động).

Kiểm tra trên Docker local (không cần Kaggle):

```bash
docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
python3 scripts/verify_replication.py              # replication, chặn ghi, checksum, backup + khôi phục
# Diễn tập mất primary (đổi stack đang chạy). Script ghi 5 user/giây, vượt giới hạn đăng ký 20/phút,
# nên stack phải chạy với AUTH_RATE_LIMIT_ENABLED=false (thêm vào .env rồi `up` lại):
python3 scripts/verify_replication.py --failover
# hoặc cho replica chậm 10 s trước khi giết primary, để thấy bước nâng áp dụng nốt relay log:
python3 scripts/verify_replication.py --failover --replica-lag 10
```

## Kịch bản read_replica (L9 phần 2: replica phục vụ đọc danh mục)

`SCENARIO = 'read_replica'`. Dựng primary + replica như kịch bản replication, rồi chạy từng cặp pha với cùng tải,
tắt rồi bật đọc danh mục từ replica (`READ_REPLICA_ENABLED`; runner khởi động lại API để đổi). Spec:
`specs/L9-read-replica/spec.md` (chỉ có ở máy nhóm).

| Pha | Users | Giây | Replica | Locustfile | Đo gì |
|---|---:|---:|---|---|---|
| mixed_off_100 / mixed_on_100 | 100 | 90 | tắt / bật | `locustfile.py` | AC-9: SELECT danh mục chạy trên server nào, CPU từng `mysqld`, p95 |
| degraded_on_30 / degraded_off_30 | 30 | 90 | bật / tắt | `locustfile_degraded.py` | AC-7: giây 30 `kill -9` primary, giây 60 bật lại; tỉ lệ GET danh mục thành công trong khoảng mất primary |
| busy_off_30 / busy_on_30 | 30 | 90 | tắt / bật | `locustfile_busy.py` | AC-10: thêm 50.000 sản phẩm `SEED-`, ghim primary vào 1 lõi, replica 1 lõi; 20 user tìm kiếm từ khoá luôn đổi + 10 user đặt hàng; so p95 `POST /api/orders` |

- **Đếm SELECT:** `performance_schema.events_statements_summary_by_digest` trên từng server, reset ngay trước pha,
  đọc ngay khi Locust dừng. "Danh mục" = tìm kiếm (trang + đếm) và chi tiết sản phẩm; câu đọc `products` của luồng
  đặt hàng (`id IN (...)`, `FOR UPDATE`, đọc lại `stock_quantity`) đếm riêng. `metadata.json` giữ 8 digest nhiều nhất
  mỗi server để kiểm lại cách phân loại.
- **Khoảng mất primary:** `locustfile_degraded.py` ghi từng request vào `degraded_*_events.tsv`; runner tính tỉ lệ
  thành công trong `[kill, bật lại]`. Primary được bật lại bằng `mysqld` trực tiếp (Ubuntu `mysqld_safe` từ chối chạy
  khi replica đang chạy); sau pha runner so checksum hai server.
- **Ghim CPU** cho mọi luồng của tiến trình (`/proc/<pid>/task`), bỏ ghim sau pha. Dưới 4 CPU thì không ghim, báo cáo
  ghi rõ.
- `LOAD_SMOKE_ONLY=1`: đủ 6 pha, 10 user, 30 s, mất primary từ giây 10 tới 20, 5.000 sản phẩm `SEED-`.
- Giới hạn: hai `mysqld`, API, Locust chung một máy; ghim CPU chỉ mô phỏng "DB chính trên máy riêng". Pha sau dùng
  dữ liệu nhiều hơn pha trước; mỗi cặp tắt/bật chạy liền nhau để so sánh công bằng nhất có thể.

Kiểm tra trên Docker local (MySQL 8.4, 2 BE + Nginx + Redis), AC-1 đến AC-6:

```bash
# .env: AUTH_RATE_LIMIT_ENABLED=false (script đăng ký + đăng nhập 100 lần)
docker compose -f compose.yaml -f compose.replication.yaml up --build -d --wait
python3 scripts/verify_read_replica.py
```

**Commit minh chứng:** `.gitignore` có `*.log`, nên `api.log` và `*_locust.log` phải thêm bằng
`git add -f performance/results/<run>/*.log`; nếu không, thư mục results sẽ thiếu log.

**Các lượt đo đã rút gọn (Sơn, 21/11–22/12):** mỗi thư mục chỉ còn `REPORT.md`. File gốc (CSV, log, HTML, JSON) nằm trong
`results/raw-evidence-sonha.tar.xz`. Giải nén ra thư mục ngoài repo để đối chiếu:

```bash
mkdir -p /tmp/raw-evidence && tar -xJf performance/results/raw-evidence-sonha.tar.xz -C /tmp/raw-evidence
```

## Giới hạn và tiêu chí nghiệm thu

- API, MySQL và Locust chia sẻ CPU/RAM Kaggle, gọi localhost, không đo mạng WAN.
- Kịch bản stress: mỗi user có sản phẩm riêng, không đo nhiều người tranh cùng SKU;
  dùng kịch bản hotspot cho mục đích đó. Hai kịch bản không thay thế nhau.
- Dữ liệu tăng giữa các pha; so sánh RPS/p95/p99 chịu ảnh hưởng warm-up và DB lớn dần.
- Chưa có SLO chính thức; không suy ra đáp ứng production chỉ từ 0 failed request.
- Báo cáo sinh kết luận số học từ CSV và quét mẫu log. Đọc log/HTML thực tế trước
  nghiệm thu; 0 dòng ERROR theo regex không chứng minh tuyệt đối không có lỗi.
- Muốn tuyên bố chạy đủ bốn pha, phải có đủ bốn dòng và log/CSV tương ứng.

## Kiểm tra offline

```powershell
python -m unittest performance.test_report
```

Đây chỉ là test converter với fixture, không phát sinh số liệu hiệu năng thật.
Locust CSV: https://docs.locust.io/en/2.32.1/retrieving-stats.html.
Kaggle notebook: https://www.kaggle.com/docs/notebooks.
