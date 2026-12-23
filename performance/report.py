"""Turn real Locust CSV outputs into a compact, auditable load-test report."""

import argparse
import csv
import json
import re
from pathlib import Path


SCENARIO_NOTES = {
    "stress": [
        "- Trọng số tác vụ mục tiêu: 60% danh sách sản phẩm, 15% chi tiết, 10% đăng nhập, "
        "10% đơn của tôi, 5% tạo đơn.",
        "- Mỗi người dùng ảo có một sản phẩm tồn kho lớn riêng; request chuẩn bị "
        "tài khoản/sản phẩm không tính vào số liệu Locust.",
    ],
    "stress_1000": [
        "- Kịch bản stress_1000: cùng workload 60/15/10/10/5 và think time 1–3 s như stress, 300 đến 1000 user để tìm "
        "điểm gãy. Có mức lỗi từ 40% thì bỏ các mức còn lại.",
        "- Pha `recover_300` chạy sau mức cao nhất trên cùng tiến trình API: so với `stress_300` để biết hệ thống có tự "
        "trở lại bình thường sau quá tải không.",
    ],
    "hotspot": [
        "- Kịch bản hotspot: mọi người dùng ảo cùng đặt 1 SKU (quantity 1), không think time.",
        "- Mỗi pha dùng một SKU nóng mới; pha `oversell_*` có tồn kho nhỏ nên lỗi "
        "`out_of_stock` là kỳ vọng, không phải lỗi hệ thống.",
        "- Locust trả exit code 1 khi có request thất bại; đọc `*_failures.csv` để phân loại.",
    ],
    "soak": [
        "- Kịch bản soak: cùng workload 60/15/10/10/5 như stress, giữ tải cố định trong thời gian dài.",
    ],
    "retry": [
        "- Kịch bản retry (CONC-03): mỗi đơn gửi xong lại gửi lần 2 với cùng Idempotency-Key, "
        "giả lập client timeout rồi gửi lại. Mọi người dùng ảo cùng mua 1 SKU, think time 0,5–1,5 s.",
        "- Pha `retry_nokey_*` không gửi header (hành vi của `main`): mỗi lần gửi lại thành đơn thứ 2, "
        "Locust ghi lỗi `duplicate_order`. Pha `retry_key_*` gửi header: lần 2 phải là 200 + "
        "`Idempotent-Replayed`.",
    ],
    "replication": [
        "- Kịch bản replication (L9): MySQL primary (cổng 3306) + replica (cổng 3307) chạy **trên cùng máy** "
        "với API và Locust, chép bất đồng bộ bằng binlog + GTID. API chỉ đọc/ghi primary.",
        "- Độ trễ replica đo bằng heartbeat: runner ghi một mốc mới lên primary mỗi 100 ms, mỗi 500 ms đọc mốc "
        "trên replica; trễ = mốc cũ nhất replica chưa áp dụng đã chờ bao lâu (0 = replica có mốc mới nhất). "
        "Replica tranh CPU với API, primary và Locust.",
        "- Pha `failover_*`: giữa pha runner `kill -9` primary, nâng replica lên (dừng nhận binlog, áp dụng hết "
        "relay log đã nhận, rồi mới `RESET REPLICA ALL` và tắt `read_only`) rồi khởi động lại API trỏ sang "
        "replica. Lỗi trong khoảng gián đoạn là kỳ vọng, "
        "và `api.log` (API cũ) có lỗi `Communications link failure` sau lúc kill; API mới ghi vào "
        "`api_after_failover.log`.",
    ],
    "read_replica": [
        "- Kịch bản read_replica (L9 phần 2): primary (3306) + replica (3307) như kịch bản replication. Mỗi cặp pha "
        "chạy cùng tải hai lần, tắt (`*_off_*`) rồi bật (`*_on_*`) đọc danh mục từ replica; runner khởi động lại "
        "API để đổi chế độ.",
        "- Số SELECT lấy từ `performance_schema` của từng server, reset ngay trước pha và đọc ngay khi Locust dừng; "
        "chỉ đếm câu chạy trên `single_store_team`. \"SELECT danh mục\" = tìm kiếm (trang + đếm) và chi tiết sản "
        "phẩm; câu đọc `products` của luồng đặt hàng (`id IN (...)`, `FOR UPDATE`, đọc lại `stock_quantity`) đếm riêng "
        "và luôn chạy trên primary.",
        "- Pha `degraded_*`: giữa pha runner `kill -9` primary rồi bật lại; lỗi đặt hàng trong khoảng đó là kỳ vọng.",
        "- Pha `busy_*`: thêm sản phẩm `SEED-`, ghim primary vào 1 lõi, replica 1 lõi, API + Locust các lõi còn lại, "
        "để mô phỏng DB chính chạy trên máy riêng và đang bận vì tìm kiếm.",
    ],
}


def read_phase(run_dir, phase, config):
    csv_path = run_dir / f"{phase}_stats.csv"
    if not csv_path.is_file():
        return None
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    aggregate = next((row for row in rows if row.get("Name", "").lower().startswith("aggregat")), None)
    if aggregate is None:
        raise ValueError(f"No aggregate row in {csv_path}")

    def number(key):
        value = aggregate.get(key)
        if value is None or value == "":
            raise ValueError(f"Missing {key} in {csv_path}")
        return float(value)

    requests = int(number("Request Count"))
    failures = int(number("Failure Count"))
    if requests < 0 or failures < 0:
        raise ValueError(f"Invalid request counts in {csv_path}")
    return {
        "phase": phase,
        "users": config["users"],
        "duration_seconds": config["duration_seconds"],
        "requests": requests,
        "failures": failures,
        "failure_percent": round(100 * failures / requests, 2) if requests else 0,
        "rps": round(number("Requests/s"), 2),
        "p50_ms": round(number("50%"), 2),
        "p95_ms": round(number("95%"), 2),
        "p99_ms": round(number("99%"), 2),
        "exit_code": config.get("exit_code", ""),
    }


def replication_sections(metadata, results):
    """Lag, backup, restore and failover tables of the replication scenario (empty for other scenarios)."""
    phases = metadata["phases"]
    lines = []
    lag = [(phase, config["replication"]) for phase, config in phases.items() if config.get("replication")]
    if lag:
        lines += [
            "",
            "## Replication master–slave",
            "",
            "`Bắt kịp` = thời gian replica cần để áp dụng hết những gì primary đã commit sau khi Locust dừng. "
            "`Checksum` so `CHECKSUM TABLE` của mọi bảng ứng dụng trên hai server sau khi bắt kịp.",
            "",
            "| Pha | Mẫu | Trễ p50 ms | Trễ p95 ms | Trễ max ms | Bắt kịp ms | Checksum |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for phase, row in lag:
            match = row.get("checksums_match")
            verdict = "" if match is None else "khớp" if match else "LỆCH: " + ", ".join(row.get("different_tables", []))
            lines.append(f"| {phase} | {row.get('samples', '')} | {row.get('lag_p50_ms', '')} | "
                         f"{row.get('lag_p95_ms', '')} | {row.get('lag_max_ms', '')} | {row.get('catchup_ms', '')} | "
                         f"{verdict} |")
    backup = [(phase, config["backup"]) for phase, config in phases.items() if config.get("backup")]
    if backup:
        p95 = {row["phase"]: row["p95_ms"] for row in results}
        lines += [
            "",
            "## Backup trên replica khi đang có tải",
            "",
            "`mysqldump --single-transaction` chạy liên tục trên replica trong suốt pha. So p95 của API với pha "
            "cùng tải nhưng không backup để thấy backup có làm chậm phía khách hay không.",
            "",
            "| Pha | Số lần dump | TB giây | Max giây | Dung lượng byte | p95 không backup ms | p95 có backup ms |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for phase, row in backup:
            reference = phase.replace("backup_on", "backup_off")
            lines.append(f"| {phase} | {row.get('dumps')} | {row.get('avg_seconds')} | {row.get('max_seconds')} | "
                         f"{row.get('bytes')} | {p95.get(reference, '')} | {p95.get(phase, '')} |")
    restore = metadata.get("restore")
    if restore:
        lines += [
            "",
            "## Khôi phục từ backup",
            "",
            f"- Dump replica lúc không tải: {restore['bytes']} byte, {restore['dump_seconds']} s "
            f"({restore['orders']} đơn).",
            f"- Khôi phục vào schema trống: {restore['restore_seconds']} s.",
            "- Checksum mọi bảng sau khôi phục: "
            + ("khớp với replica." if restore["checksums_match"]
               else "LỆCH: " + ", ".join(restore["different_tables"]) + "."),
        ]
    failover = [(phase, config["failover"]) for phase, config in phases.items() if config.get("failover")]
    if failover:
        lines += [
            "",
            "## Failover: mất primary giữa lúc đặt hàng",
            "",
            "`RTO` = từ lúc `kill -9` primary tới đơn 201 đầu tiên của API mới. `Tồn đọng` = số giao dịch "
            "replica đã nhận nhưng chưa áp dụng lúc bắt đầu nâng (replica chậm bao nhiêu), `Áp dụng nốt` = thời "
            "gian áp dụng hết chúng trước khi reset. `Mất` = đơn API cũ đã trả 201 nhưng không có trên replica "
            "được nâng lên, đếm ngay sau khi nâng, trước khi API mới ghi gì (RPO, tính bằng số đơn). "
            "`Cấp lại` = mã đơn trả 201 hai lần: primary mới cấp lại mã của một đơn nó không nhận được, "
            "dấu hiệu mất đơn độc lập với cột `Mất`. Chép bất đồng bộ nên `Mất` > 0 là có thể khi primary chết "
            "trước khi kịp gửi binlog.",
            "",
            "| Pha | Kill sau giây | Tồn đọng | Áp dụng nốt s | Nâng replica s | API sẵn sàng s | RTO s | "
            "201 từ primary cũ | Mất | Cấp lại | 201 sau failover | Kho sau failover | Kết quả |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
        ]
        for phase, row in failover:
            stock = row.get("stock_integrity", {})
            cells = [row.get(key, "–") for key in (
                "kill_after_seconds", "pending_at_promote", "apply_seconds", "promote_seconds",
                "api_ready_seconds", "rto_seconds", "acknowledged_old_primary", "lost_acknowledged_orders",
                "reused_order_ids", "acknowledged_after_kill")]
            lines.append(f"| {phase} | " + " | ".join(str(cell) for cell in cells) + " | "
                         f"{'OK' if stock.get('ok') else 'FAIL'} ({stock.get('products_checked')} SP) | "
                         f"{'OK' if row.get('ok') else 'KHÔNG'} |")
    return lines


def named_p95(run_dir, phase, name):
    """p95 of one request name in a phase's *_stats.csv, or None."""
    path = run_dir / f"{phase}_stats.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        row = next((item for item in csv.DictReader(stream) if item.get("Name") == name), None)
    return float(row["95%"]) if row and row.get("95%") not in (None, "", "N/A") else None


def read_replica_sections(metadata, results, run_dir):
    """Tables for spec L9 part 2 (AC-9, AC-7, AC-10); empty for other scenarios."""
    phases = metadata["phases"]
    p95 = {row["phase"]: row["p95_ms"] for row in results}
    lines = []

    def onoff(config):
        return "bật" if config.get("read_replica") else "tắt"

    mixed = [(phase, config) for phase, config in phases.items()
             if config.get("statements") and phase.startswith("mixed")]
    if mixed:
        lines += [
            "",
            "## Đọc danh mục từ replica: SELECT trên từng server (AC-9)",
            "",
            "`% replica` = phần SELECT danh mục chạy trên replica. CPU = trung bình % của một lõi trong pha.",
            "",
            "| Pha | Replica | SELECT danh mục primary | SELECT danh mục replica | % replica | SELECT sản phẩm khi đặt hàng (primary) | "
            "CPU primary | CPU replica | CPU API | p95 ms |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for phase, config in mixed:
            counts, cpu = config["statements"], config.get("cpu_mean_percent", {})
            share = counts.get("replica_catalog_share")
            lines.append(f"| {phase} | {onoff(config)} | {counts['primary']['catalog_selects']} | "
                         f"{counts['replica']['catalog_selects']} | "
                         f"{'' if share is None else round(100 * share, 1)} | "
                         f"{counts['primary'].get('other_product_selects', '')} | "
                         f"{cpu.get('mysqld', '')} | {cpu.get('mysqld_2', '')} | {cpu.get('api', '')} | "
                         f"{p95.get(phase, '')} |")
    degraded = [(phase, config) for phase, config in phases.items() if config.get("outage")]
    if degraded:
        lines += [
            "",
            "## Xem sản phẩm khi mất DB chính (AC-7)",
            "",
            "Tỉ lệ thành công tính trên từng request, trong khoảng từ lúc `kill -9` primary tới lúc primary chạy lại.",
            "",
            "| Pha | Replica | Kill ở giây | Primary chết s | GET danh mục trong khoảng | Thành công % | "
            "Đặt hàng trong khoảng | Thành công % | GET danh mục ngoài khoảng, thành công % |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for phase, config in degraded:
            row = config["outage"]
            inside, outside = row.get("outage", {}), row.get("outside", {})
            catalog, order = inside.get("catalog", {}), inside.get("order", {})
            lines.append(f"| {phase} | {onoff(config)} | {row.get('kill_at_seconds', '')} | "
                         f"{row.get('seconds_down', '')} | {catalog.get('requests', 0)} | "
                         f"{catalog.get('success_percent', '')} | {order.get('requests', 0)} | "
                         f"{order.get('success_percent', '')} | "
                         f"{outside.get('catalog', {}).get('success_percent', '')} |")
    busy = [(phase, config) for phase, config in phases.items() if phase.startswith("busy")]
    if busy:
        lines += [
            "",
            "## DB chính bận: đặt hàng có nhanh hơn khi tìm kiếm chạy trên replica? (AC-10)",
            "",
            "| Pha | Replica | Ghim CPU | p95 đặt hàng ms | p95 tìm kiếm ms | SELECT danh mục primary | "
            "SELECT danh mục replica | CPU primary | CPU replica |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for phase, config in busy:
            counts, cpu = config.get("statements", {}), config.get("cpu_mean_percent", {})
            pinning = config.get("pinning")
            if pinning:
                verified = pinning.get("verified")
                pinned = (f"primary {pinning['primary']}, replica {pinning['replica']}"
                          + ("" if verified is None else " (đã xác nhận)" if all(verified.values())
                             else " (KHÔNG ghim được: " + ", ".join(k for k, v in verified.items() if not v) + ")"))
            else:
                pinned = "không (< 4 CPU)"
            lines.append(f"| {phase} | {onoff(config)} | {pinned} | "
                         f"{named_p95(run_dir, phase, 'POST /api/orders')} | "
                         f"{named_p95(run_dir, phase, 'GET /api/products/search (busy)')} | "
                         f"{counts.get('primary', {}).get('catalog_selects', '')} | "
                         f"{counts.get('replica', {}).get('catalog_selects', '')} | "
                         f"{cpu.get('mysqld', '')} | {cpu.get('mysqld_2', '')} |")
    return lines


# Proposed limits (docs/so-do-va-ke-hoach.md, M1 and M2); the team has not agreed on them yet.
MIN_AVAILABILITY = 99.0
P95_LIMITS_MS = {
    "GET /api/products": 100, "GET /api/products/{id}": 100, "GET /api/orders/me": 100,
    "POST /api/orders": 200, "POST /api/auth/login": 500,
}


def average_cpu(run_dir, phase, column):
    """Mean of a *_resources.csv column after the 10 s ramp-up, or None."""
    path = run_dir / f"{phase}_resources.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8-sig", newline="") as stream:
        values = [float(row[column]) for row in csv.DictReader(stream)
                  if row.get(column) and float(row["elapsed_s"]) > 10]
    return round(sum(values) / len(values)) if values else None


def capacity_sections(results, run_dir):
    """Per-API p95 and availability of every load level, and the highest level that keeps the proposed limits."""
    lines = [
        "",
        "## Sức chứa theo ngưỡng đề xuất",
        "",
        f"Đạt khi availability (% request thành công) ≥ {MIN_AVAILABILITY:g}% và p95 từng API không vượt ngưỡng ở dòng "
        "đầu. Ngưỡng là đề xuất, nhóm chưa chốt. CPU máy gồm cả API, MySQL và Locust; CPU Locust gần 100% (một lõi) thì "
        "máy phát tải là chỗ nghẽn, không kết luận về hệ thống ở mức đó.",
        "",
        "| Pha | Users | Availability % | " + " | ".join(f"`{name}`" for name in P95_LIMITS_MS)
        + " | CPU máy % | CPU Locust % | Đạt |",
        "|---|---:|---:|" + "---:|" * len(P95_LIMITS_MS) + "---:|---:|---|",
        f"| ngưỡng | | {MIN_AVAILABILITY:g} | " + " | ".join(str(limit) for limit in P95_LIMITS_MS.values()) + " | | | |",
    ]
    capacity, still_passing = None, True
    for row in results:
        phase = row["phase"]
        p95 = {name: named_p95(run_dir, phase, name) for name in P95_LIMITS_MS}
        availability = round(100 - row["failure_percent"], 2)
        passed = row["requests"] > 0 and availability >= MIN_AVAILABILITY and all(
            p95[name] is not None and p95[name] <= limit for name, limit in P95_LIMITS_MS.items())
        if phase.startswith("stress"):
            still_passing = still_passing and passed
            capacity = row["users"] if still_passing else capacity
        cells = [p95[name] for name in P95_LIMITS_MS]
        cells += [average_cpu(run_dir, phase, "system_cpu_percent"), average_cpu(run_dir, phase, "locust_cpu_percent")]
        lines.append(f"| {phase} | {row['users']} | {availability:g} | "
                     + " | ".join("–" if cell is None else f"{cell:g}" for cell in cells)
                     + f" | {'Đạt' if passed else 'KHÔNG'} |")
    return lines + ["", "Mức cao nhất mà nó và mọi mức thấp hơn đều đạt: "
                    + (f"**{capacity} user**." if capacity else "**không có**.")]


def build_report(run_dir):
    metadata = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    results = [read_phase(run_dir, phase, metadata["phases"][phase])
               for phase in metadata["phases"]]
    if any(row is None for row in results):
        raise ValueError("Metadata contains a phase without its Locust CSV")
    if not results:
        raise ValueError("No Locust phase CSV files found")

    fields = list(results[0])
    with (run_dir / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    scenario = metadata.get("scenario", "stress")
    lines = [
        "# Báo cáo kiểm thử tải Single Store Team",
        "",
        f"- Kịch bản: `{scenario}`",
        f"- Thời điểm UTC: {metadata['started_at_utc']}",
        f"- Git commit: `{metadata['git_commit']}`",
        f"- Nơi chạy: {metadata['environment']}",
        f"- CPU: {metadata['cpu_count']} luồng; RAM: {metadata['memory_gb']} GiB",
        f"- Java: {metadata['java_version']}",
        f"- MySQL: {metadata['mysql_version']}",
        f"- Locust: {metadata['locust_version']}",
        "- API và MySQL chạy trên cùng phiên CPU; Locust gọi qua localhost.",
        *SCENARIO_NOTES.get(scenario, []),
        "",
        "| Pha | Users | Giây | Requests | Lỗi | Lỗi % | RPS | p50 ms | p95 ms | p99 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        lines.append("| {phase} | {users} | {duration_seconds} | {requests} | {failures} | "
                     "{failure_percent} | {rps} | {p50_ms} | {p95_ms} | {p99_ms} |".format(**row))
    if metadata.get("high_skipped_reason"):
        lines += ["", f"Pha tải cao đã bỏ qua: {metadata['high_skipped_reason']}."]
    if metadata.get("breakpoint_reason"):
        lines += ["", f"Dừng tăng tải: {metadata['breakpoint_reason']}."]
    if scenario == "stress_1000":
        lines += capacity_sections(results, run_dir)
    integrity = [(label, config[key]) for phase, config in metadata["phases"].items()
                 for key, label in (("integrity", phase), ("integrity_replica", f"{phase} (replica)"))
                 if config.get(key)]
    if integrity:
        lines += [
            "",
            "## Toàn vẹn tồn kho SKU nóng",
            "",
            "Đúng khi `tồn đầu − đã bán = tồn cuối`, tổng `inventory_movements` = tồn cuối, "
            "tồn cuối ≥ 0 và không bán vượt tồn đầu. Runner chờ các đơn còn xếp hàng commit xong "
            "rồi đọc cả bốn số trong một câu SQL (cùng một snapshot). Số 201 của Locust chỉ để "
            "đối chiếu: request cuối có thể hoàn tất sau khi Locust dừng.",
            "",
            "| Pha | Tồn đầu | Đã bán | Đơn DB | 201 Locust | Tồn cuối | Tổng movements | Kết quả |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
        for phase, row in integrity:
            lines.append(f"| {phase} | {row['initial_stock']} | {row['sold']} | {row['orders_created']} | "
                         f"{row['locust_201']} | {row['stock_after']} | {row['movements_sum']} | "
                         f"{'OK' if row['ok'] else 'FAIL'} |")
    idempotency = [(phase, config["idempotency"]) for phase, config in metadata["phases"].items()
                   if config.get("idempotency")]
    if idempotency:
        lines += [
            "",
            "## Gửi lại cùng Idempotency-Key",
            "",
            "`Key OK` = số request lần đầu thành công (mỗi request một key). Đúng khi số đơn trong DB "
            "bằng số key; cho phép dư tối đa bằng số user vì request đang chạy lúc Locust dừng vẫn có "
            "thể commit. Pha `nokey` là mốc trước cải tiến nên kỳ vọng ~2 đơn/key.",
            "",
            "| Pha | Key OK | Đơn DB | Đơn dư | Đơn/key | Một đơn mỗi key |",
            "|---|---:|---:|---:|---:|---|",
        ]
        for phase, row in idempotency:
            lines.append(f"| {phase} | {row['keys_ok']} | {row['orders_created']} | {row['extra_orders']} | "
                         f"{row['orders_per_key']} | {'OK' if row['ok'] else 'KHÔNG'} |")
    lines += replication_sections(metadata, results)
    lines += read_replica_sections(metadata, results, run_dir)
    locks = [(phase, config["innodb"]) for phase, config in metadata["phases"].items()
             if config.get("innodb")]
    if locks:
        lines += [
            "",
            "## Tranh chấp khoá InnoDB (chênh lệch trong pha)",
            "",
            "| Pha | Row lock waits | Row lock time ms | Lock timeouts | Deadlocks |",
            "|---|---:|---:|---:|---:|",
        ]
        for phase, row in locks:
            lines.append(f"| {phase} | {row.get('Innodb_row_lock_waits', '')} | "
                         f"{row.get('Innodb_row_lock_time', '')} | {row.get('lock_timeouts', '')} | "
                         f"{row.get('lock_deadlocks', '')} |")
    lines += [
        "",
        "## Đối chiếu tự động",
        "",
        f"- Tổng request trong các pha có CSV: {sum(row['requests'] for row in results)}; "
        f"tổng request thất bại: {sum(row['failures'] for row in results)}.",
        f"- RPS từ pha đầu đến pha cuối có số liệu: {results[0]['rps']} → {results[-1]['rps']}; "
        f"p95 trong khoảng {min(row['p95_ms'] for row in results)}–{max(row['p95_ms'] for row in results)} ms.",
        "- Số liệu chỉ mô tả các pha có trong bảng; một pha smoke không chứng minh toàn bộ bốn mức tải.",
        "- Các pha chạy tuần tự trên cùng database, dữ liệu người dùng/đơn tăng dần; "
        "đây là giới hạn của phép so sánh giữa các pha.",
        "- Kết quả chỉ mô tả commit và môi trường ở trên, không phải cam kết hiệu năng production.",
        "",
        "## Tệp minh chứng",
        "",
        "`metadata.json`, `summary.csv`, `*_stats.csv`, `*_failures.csv`, "
        "`*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`"
        + ("; replication: `*_replication.csv`, `failover_*_acks.tsv`, `api_after_failover.log`, "
           "`replica_mysqld.log`." if scenario == "replication" else
           "; read_replica: `degraded_*_events.tsv`, `api_read_replica_*.log`, `replica_mysqld.log`."
           if scenario == "read_replica" else "."),
        "",
    ]
    api_log = run_dir / "api.log"
    if api_log.is_file():
        suspicious = [line for line in api_log.read_text(encoding="utf-8", errors="replace").splitlines()
                      if re.search(r"\bERROR\b|\b[A-Za-z]*Exception\b", line)]
        lines += [f"- Quét api.log: {len(suspicious)} dòng có mẫu ERROR/Exception. "
                  "Đây là bộ lọc văn bản, không thay thế đọc log hoặc chứng minh tuyệt đối không có lỗi."]
    else:
        lines += ["- Chưa có api.log: chưa thể đối chiếu log ứng dụng."]
    lines += ["- Đối chiếu thêm *_failures.csv, *_exceptions.csv, HTML và commit trước khi nghiệm thu.", ""]
    (run_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    for result in build_report(args.run_dir):
        print(result)
