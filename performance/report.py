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
    integrity = [(phase, config["integrity"]) for phase, config in metadata["phases"].items()
                 if config.get("integrity")]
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
        "`*_stats_history.csv`, `*_report.html`, `*_resources.csv`, `*_locust.log`, `api.log`.",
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
