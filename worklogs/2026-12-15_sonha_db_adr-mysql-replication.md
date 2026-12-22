---
worklog_id: "WL-20261215-SONHA-001"
title: "ADR L9: MySQL primary–replica (master–slave), backup từ replica, failover, replica phục vụ đọc danh mục"
date: "2026-12-15"
author:
  name: "Hà Xuân Sơn"
  username: "Sonha"
  student_id: "Chưa ghi nhận"
  role: "Developer"
time_spent: "Chưa ghi nhận"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "db"
status: "completed"
task_ref:
  issue: "L9 Sao lưu / dự phòng DB (sheet tiến độ nhóm 14)"
  branch: "feat/l9-mysql-replication, feat/l9-read-replica"
  commits:
    - "e388048"
    - "b300b7b"
    - "b694151"
    - "23a3b20"
    - "5969512"
tags:
  - "adr"
  - "availability"
  - "replication"
  - "backup-restore"
  - "failover"
  - "read-replica"
---

# ADR L9: MySQL primary–replica, backup từ replica, failover thủ công

**Trạng thái quyết định:** Chấp nhận. Đã đo trên Kaggle hai lần: lần 1 tìm ra lỗi quy trình nâng replica, lần 2
sau khi sửa. Đã diễn tập trên Docker local với MySQL 8.4 và 2 backend (mục 5).

## 1. Vấn đề

Cả hệ thống chỉ có **một MySQL**. Hai backend sau Nginx (L4) đã bỏ được điểm chết ở tầng ứng dụng, nhưng DB vẫn
là điểm chết duy nhất (single point of failure):

| Sự cố | Trước L9 |
|---|---|
| Máy/tiến trình MySQL chết | Toàn bộ hệ thống ngừng tới khi dựng lại DB; dữ liệu trên đĩa hỏng là mất hết |
| Xoá/sửa nhầm dữ liệu | Không có bản chụp nào để quay lại |
| Muốn sao lưu khi đang bán | Dump trên chính DB đang phục vụ khách, cạnh tranh I/O với luồng đặt hàng |

Thuộc tính chất lượng: **Availability** (khả năng phục hồi sau lỗi) và **Recoverability** (khôi phục dữ liệu).

## 2. Quyết định

```
API-1, API-2 ──đọc + ghi──► MySQL primary ──binlog (ROW + GTID), bất đồng bộ──► MySQL replica (read-only)
                                                                                  │
                                       mysqldump --single-transaction định kỳ ◄───┘ → file .sql.gz (giữ 7 bản)
```

| Tactic (Bass) | Hiện thực |
|---|---|
| Passive redundancy / warm spare | Replica chép liên tục, `super_read_only` chặn mọi lệnh ghi nhầm |
| Backup / restore | `mysqldump` chạy **trên replica**, xoay vòng 7 bản; có bước kiểm khôi phục vào schema trống |
| Failover thủ công | Kill primary → nâng replica (quy trình mục 3) → trỏ `DB_PRIMARY_HOST` sang replica → `up` lại 2 API |

- Toàn bộ nằm trong `compose.replication.yaml` (dùng kèm `compose.yaml`); **không sửa dòng Java nào**,
  `compose.yaml` và CI giữ nguyên.
- API vẫn đọc/ghi primary. Replica **chưa** phục vụ đọc (xem mục 4).
- Phân biệt: replica chép cả lỗi (xoá nhầm ở primary thì replica xoá theo ngay), nên chỉ cứu được trường hợp
  **máy chết**; backup là bản chụp theo thời điểm, cứu trường hợp **dữ liệu hỏng**. Cần cả hai.

## 3. Phát hiện quan trọng: nâng replica sai quy trình làm mất đơn

Kaggle lần 1 (`e388048`) nâng replica bằng `STOP REPLICA; RESET REPLICA ALL` ngay sau khi giết primary.
`RESET REPLICA ALL` **xoá relay log**. Lúc đó replica đang chậm khoảng 3 s, nên những gì nó đã nhận nhưng chưa áp
dụng bị vứt bỏ:

- **210 đơn đã trả 201 cho khách bị mất** (mã 4289–4498, trả 201 trong 3 s cuối trước khi kill).
- Primary mới cấp lại đúng 210 mã đó cho đơn mới, nên mỗi mã có hai đơn khác nhau trong file `failover_30_acks.tsv`.
- Log replica ghi rõ luồng áp dụng bị dừng giữa chừng (`Coordinator thread ... stopped in the middle of
  assigning a group of events`).
- Runner lần 1 còn báo sai "mất 0": nó đếm sau khi API mới đã ghi đơn trùng mã. RTO cũng tính sai (0,0 s) vì lấy
  phản hồi về muộn của API cũ.

**Quy trình đúng (commit `b300b7b`):**
1. `STOP REPLICA IO_THREAD`: thôi nhận từ primary đã chết.
2. Đọc `RECEIVED_TRANSACTION_SET`, chờ `WAIT_FOR_EXECUTED_GTID_SET` tới khi replica áp dụng hết phần đã nhận.
3. Rồi mới `STOP REPLICA; RESET REPLICA ALL`, tắt `read_only` / `super_read_only`.

Runner cũng được sửa: chụp danh sách mã đơn trên replica **ngay sau khi nâng, trước khi API mới ghi**, đếm thêm
mã đơn bị cấp lại làm bằng chứng thứ hai, RTO tính tới đơn 201 đầu tiên của API mới.

## 4. Đánh đổi và phương án đã cân nhắc

| Phương án | Vì sao chưa chọn |
|---|---|
| Chép **bán đồng bộ** (semi-sync) | Chặn được phần dữ liệu primary chưa kịp gửi khi chết (RPO = 0 thật sự), đổi lại mỗi lần ghi phải chờ replica xác nhận, tăng độ trễ đặt hàng. Là bước tiếp theo nếu cần |
| Group Replication / InnoDB Cluster, failover tự động | Cần ≥ 3 node và công cụ điều phối (MySQL Router, Orchestrator); quá nặng so với phạm vi môn |
| Cho replica phục vụ đọc (tách đọc/ghi) | Đã làm ở phần 2 (mục 7), chỉ cho danh mục sản phẩm |
| Backup trên primary | Đơn giản hơn nhưng cạnh tranh tài nguyên với luồng đặt hàng |

Đánh đổi chấp nhận:
- **Bất đồng bộ:** primary chết trước khi gửi binlog thì phần đó mất. Lần đo 2 không mất đơn nào, nhưng đây không
  phải đảm bảo.
- **Failover làm tay:** gián đoạn khoảng 26 s, phần lớn là thời gian khởi động lại API. Cần người trực.
- Tốn thêm một MySQL (RAM, đĩa) và cấu hình binlog trên primary.
- Sau failover không còn replica; phải dựng replica mới từ primary mới.

## 5. Kiểm chứng

**Kaggle** (4 CPU, MySQL 8.0.46; primary, replica, API và Locust chung một máy nên số chỉ cho xu hướng).
Số liệu: `performance/results/20261215T093517Z_replication_before_fix/` (lần 1) và
`performance/results/20261215T160045Z_replication/` (lần 2).

| Chỉ số | Lần 1 (`e388048`) | Lần 2 (`b300b7b`) |
|---|---|---|
| Trễ replica p95, tải hỗn hợp 100 user | 1,3 ms | 0,8 ms |
| Trễ replica p95 / max, hotspot 100 user | 101 / 201 ms | 0,8 / 101 ms |
| Checksum 9 bảng primary và replica, 4 pha | khớp | khớp |
| Tồn kho SKU nóng trên cả hai DB | đúng | đúng |
| p95 khách: không backup / backup liên tục | 110 / 110 ms | 80 / 81 ms |
| Một lần dump replica | 0,13 s | 0,08 s |
| Khôi phục vào schema trống | 4,46 s, khớp | 3,64 s, khớp |
| Failover: đơn đã trả 201 bị mất | **210** (runner báo sai là 0) | **0 / 2751** |
| Mã đơn bị cấp lại | 210 | 0 |
| RTO (kill → đơn 201 đầu tiên trên primary mới) | khoảng 33 s (runner báo sai là 0,0) | 25,95 s |
| Nâng replica | 0,21 s | 0,23 s |

Lần 2, lúc kill replica không bị chậm (0 giao dịch tồn đọng), nên bước "áp dụng nốt relay log" chưa được thử
dưới tải trên Kaggle. Phần đó được kiểm bằng diễn tập local.

**Docker local** (MySQL 8.4, 2 backend + Nginx + Redis), `scripts/verify_replication.py --failover --replica-lag 10`.
Tuỳ chọn này cho luồng áp dụng của replica đứng yên 10 s trước khi giết primary, mô phỏng replica bị chậm:

| Quy trình nâng | Giao dịch tồn đọng | Đơn ghi đã xác nhận bị mất |
|---|---|---|
| Cũ: `STOP REPLICA; RESET REPLICA ALL` | không đo | **33 / 48** |
| Mới: áp dụng hết relay log rồi mới reset | 34, áp dụng trong 0,6 s | **0 / 50** |

Các kiểm tra khác của script đều đạt: replica từ chối ghi, đơn ghi qua API xuất hiện trên replica trong ≤ 123 ms,
checksum khớp, backup khôi phục được.

Test tự động: `python3 -m unittest performance.test_failover performance.test_report` và
`python3 -m unittest discover -s scripts -p 'test_*.py'` đều xanh. `test_failover` dựng lại đúng tình huống
210 đơn của lần 1 và khẳng định runner mới báo đúng con số.

## 6. Việc tiếp theo

- [x] Cho replica phục vụ đọc danh sách/tìm kiếm sản phẩm: phần 2, mục 7.
- [ ] Tách kết nối của probe khỏi pool đọc danh mục, và không coi pool cạn là replica chết (mục 7.5).
- [ ] Cân nhắc semi-sync nếu yêu cầu RPO = 0 tuyệt đối.
- [ ] Lỗi có sẵn, không thuộc L9: đặt `BOOTSTRAP_ADMIN_*` thì 2 backend cùng tạo admin lúc khởi động, một backend
  lỗi trùng email rồi tắt.

## 7. Phần 2: replica phục vụ đọc danh mục sản phẩm

Spec, plan, tasks: `specs/L9-read-replica/` (để ở máy nhóm). Nhánh `feat/l9-read-replica`.

### 7.1 Vấn đề

Sau phần 1, replica chỉ đứng chờ. Mọi truy vấn, kể cả xem sản phẩm, vẫn chạy trên DB chính; DB chính chết thì
khách xem sản phẩm cũng lỗi. Số đo phần 1 cho thấy ở tải hỗn hợp DB chính **chưa phải nút thắt** (CPU 6% một lõi,
API 65%), nên mục tiêu không phải làm khách nhanh hơn ngay, mà là **Availability** (xem được sản phẩm khi mất DB
chính) và **sức chứa phần đọc** khi DB chính bận.

### 7.2 Quyết định

| Vấn đề | Pattern / tactic | Hiện thực |
|---|---|---|
| DB chính gánh cả đọc lẫn ghi | Read replica, tách đọc/ghi theo truy vấn | Port `ProductCatalog`: chỉ `ProductService.search/getById` (danh sách, tìm kiếm, chi tiết sản phẩm public) được đọc replica. Giỏ, đơn, tồn kho khi đặt hàng, tài khoản, admin luôn đọc DB chính |
| Replica có thể chậm | Bounded staleness | `ReplicaFreshness` hỏi `gtid_executed` của DB chính mỗi 200 ms, kiểm replica đã có tới đâu (`GTID_SUBSET`); replica chậm quá 500 ms thì đọc DB chính |
| Dữ liệu cũ lọt vào cache | Xoá cache lần 2 sau 750 ms (delayed double invalidation), dựa trên generation key sẵn có | Khách thấy giá mới chậm nhất khoảng 750 ms sau khi admin sửa (spec: ≤ 1 s) |
| Một DB chết | Giảm cấp + thử nguồn còn lại | Không kết nối được DB này thì đọc DB kia; DB chính chết thì danh mục vẫn đọc replica |

Mặc định tắt (`READ_REPLICA_ENABLED`), bật trong `compose.replication.yaml`. Không đổi API, không đổi schema.

Phương án loại: định tuyến toàn cục theo `readOnly` (`AbstractRoutingDataSource`), dễ đưa nhầm giỏ/đơn sang replica;
`Seconds_Behind_Source`, chỉ chính xác tới giây và đứng yên khi không có giao dịch.

### 7.3 Kết quả

**Docker local** (MySQL 8.4, 2 BE + Nginx + Redis), `scripts/verify_read_replica.py`:

| AC | Kiểm | Kết quả |
|---|---|---|
| AC-1 | 200 lần tìm kiếm từ khoá mới + chi tiết, đếm SELECT `products` theo `performance_schema` | 401 trên replica, 0 trên DB chính |
| AC-2 | Dừng luồng áp dụng của replica; đặt đơn rồi đọc ngay | 100/100 thấy đơn |
| AC-3 | như trên; đăng ký → đăng nhập, sửa giỏ → xem giỏ | 100/100 mỗi loại |
| AC-4 | như trên; admin đổi giá → đặt hàng | 10/10 dùng giá và tồn kho mới |
| AC-5 | Tắt hẳn container replica | 100/100 GET danh mục trả 200, chậm nhất 6 ms |
| AC-6 | 20 lần admin đổi giá, đọc qua Nginx; replica bình thường và bị dừng 10 s | giá mới hiện chậm nhất 765 ms / 752 ms |
| AC-8 | `mvn verify` (cả bộ test API sản phẩm chạy lại với replica bật) | 233 test xanh, ArchUnit xanh |

**Kaggle** (`performance/results/20261215T192700Z_read_replica/`, commit `5969512`; 4 CPU, MySQL 8.0.46). Mỗi cặp
chạy cùng tải, tắt rồi bật:

| AC | Chỉ số | Tắt | Bật |
|---|---|---|---|
| AC-7 | GET danh mục thành công trong 34 s DB chính chết | 15,9% (88 lần) | **100% (528/528)** |
| AC-9 | SELECT danh mục trên DB chính / replica, 100 user hỗn hợp, 90 s | 24 / 0 | **0 / 24** |
| AC-9 | CPU DB chính (% một lõi) | 4,7 | 5,2 (**không giảm**) |
| AC-9 | p95 phía khách | 110 ms | 110 ms |
| AC-10 | p95 đặt hàng khi DB chính bận (ghim 1 lõi, 50.000 sản phẩm, 20 người tìm kiếm) | 1.300 ms | **190 ms (−85%)** |
| AC-10 | Tổng RPS | 18,4 | 28,3 |
| AC-10 | p95 tìm kiếm | 2.900 ms | 4.400 ms (chậm hơn) |
| — | Checksum hai DB sau mỗi pha (6 pha) | khớp | khớp |

Đọc kết quả:
- **AC-7** là lợi ích rõ nhất: mất DB chính thì đặt hàng vẫn lỗi (cần failover), nhưng khách vẫn xem được sản phẩm.
- **AC-9 đạt một nửa:** truy vấn danh mục đã rời DB chính 100%, nhưng nhờ cache chỉ có 24 câu như vậy trong 90 s,
  so với khoảng 430 câu đọc `products` của luồng đặt hàng, nên CPU DB chính không đổi đo được. Ở tải hiện có, tách
  đọc không làm khách nhanh hơn, đúng như dự đoán ở mục 7.1.
- **AC-10:** khi DB chính bận, chuyển tìm kiếm sang replica giúp đặt hàng nhanh hơn rõ rệt. Đổi lại, tìm kiếm chậm
  hơn vì replica cũng chỉ có 1 lõi và còn phải chép dữ liệu.

### 7.4 Phát hiện khi đo (lần Kaggle trước, commit `23a3b20`, `performance/results/20261215T183932Z_read_replica_before_fix/`)

1. **Thử lại ở DB kia khi truy vấn chỉ chậm làm quá tải nặng thêm (retry storm).** Bản đầu đặt giới hạn 1 s cho mỗi
   truy vấn danh mục; quá hạn thì chạy lại ở DB kia. Khi cả hai DB bận, mỗi truy vấn chậm chạy hai lần rồi trả 500:
   **17% tìm kiếm lỗi**, trong khi tắt replica chỉ chậm chứ không lỗi. Sửa (`5969512`): chỉ thử DB kia khi **không kết
   nối được**; truy vấn chậm chờ tới 10 s như luồng đặt hàng. Lần đo sau: 2 lỗi (1 hết giờ chờ, 1 lỗi 500) trên 2.533 request.
2. **Ghim CPU không có tác dụng trên Kaggle:** container không cho root đổi CPU của tiến trình thuộc user `mysql`
   (thiếu `CAP_SYS_NICE`), lỗi bị nuốt, DB chính vẫn dùng 324% CPU. Sửa: chạy `taskset` dưới user sở hữu tiến trình
   và đọc lại `/proc` để xác nhận; báo cáo ghi rõ đã ghim được hay không.

### 7.5 Đánh đổi và giới hạn

- Dữ liệu danh mục có thể cũ tối đa khoảng 750 ms. Khi replica khoẻ, giá mới thường hiện sau khoảng 750 ms chứ không
  ngay lập tức: lần đọc ngay sau khi sửa trúng replica chưa kịp áp dụng, giá cũ vào cache, lần xoá thứ hai dọn nó.
- Mỗi BE hỏi GTID 5 lần/giây trên mỗi DB; phụ thuộc MySQL GTID (không có thì luôn đọc DB chính).
- Hai cách viết cùng một truy vấn (JPQL cũ, SQL mới); `ProductCatalogSqlTest` giữ chúng khớp nhau.
- **Pool cạn bị hiểu là replica chết.** Ở pha `busy_on_30`, pool đọc 10 kết nối của replica cạn; probe dùng chung pool
  nên lấy kết nối quá 250 ms và đánh dấu replica "không kết nối được" (52 lần), và một số lần đọc cũng chuyển về DB
  chính (543 SELECT danh mục vẫn chạy trên DB chính). Hệ thống vẫn đúng và không lỗi, nhưng DB chính không được cô
  lập hoàn toàn. Hướng sửa: probe dùng kết nối riêng, và phân biệt pool cạn với server chết.
- Ghim CPU trên một máy chỉ mô phỏng "DB chính chạy trên máy riêng"; hai máy thật có thể cho số khác.

