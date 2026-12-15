"""Small offline check for the CSV-to-report converter."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from performance.report import build_report


class ReportTest(unittest.TestCase):
    def test_reads_aggregate_and_writes_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            metadata = {
                "started_at_utc": "2026-09-24T00:00:00+00:00",
                "git_commit": "example-sha", "environment": "test fixture",
                "cpu_count": 4, "memory_gb": 30, "java_version": "21",
                "mysql_version": "8.4", "locust_version": "2.32.1",
                "phases": {"smoke": {"users": 5, "duration_seconds": 60, "exit_code": 0}},
            }
            (run_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            with (run_dir / "smoke_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=[
                    "Name", "Request Count", "Failure Count", "Requests/s",
                    "50%", "95%", "99%",
                ])
                writer.writeheader()
                writer.writerow({"Name": "Aggregated", "Request Count": 100,
                                 "Failure Count": 1, "Requests/s": 10,
                                 "50%": 20, "95%": 50, "99%": 90})
            result = build_report(run_dir)
            self.assertEqual(result[0]["failure_percent"], 1)
            self.assertEqual(result[0]["p95_ms"], 50)
            self.assertTrue((run_dir / "summary.csv").is_file())
            self.assertIn("example-sha", (run_dir / "REPORT.md").read_text(encoding="utf-8"))
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Chưa có api.log", report)
            self.assertNotIn("Nhận xét cần hoàn thiện", report)
            (run_dir / "api.log").write_text("INFO started\nERROR database failed\nTestException: fixture\n", encoding="utf-8")
            build_report(run_dir)
            self.assertIn("2 dòng có mẫu ERROR/Exception", (run_dir / "REPORT.md").read_text(encoding="utf-8"))

    def test_hotspot_report_shows_integrity_and_lock_contention(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            phases = {}
            for phase, ok in (("hotspot_10", True), ("oversell_100", False)):
                phases[phase] = {
                    "users": 10, "duration_seconds": 60, "exit_code": 1,
                    "innodb": {"Innodb_row_lock_waits": 42, "Innodb_row_lock_time": 1234,
                               "lock_timeouts": 0, "lock_deadlocks": 0},
                    "integrity": {"initial_stock": 300, "sold": 300, "orders_created": 300,
                                  "locust_201": 299, "stock_after": 0, "movements_sum": 0, "ok": ok},
                }
                with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=[
                        "Name", "Request Count", "Failure Count", "Requests/s", "50%", "95%", "99%",
                    ])
                    writer.writeheader()
                    writer.writerow({"Name": "Aggregated", "Request Count": 400, "Failure Count": 100,
                                     "Requests/s": 40, "50%": 30, "95%": 80, "99%": 120})
            (run_dir / "metadata.json").write_text(json.dumps({
                "started_at_utc": "2026-11-20T00:00:00+00:00", "git_commit": "hot-sha",
                "environment": "test fixture", "scenario": "hotspot", "cpu_count": 4,
                "memory_gb": 30, "java_version": "21", "mysql_version": "8.0",
                "locust_version": "2.32.1", "phases": phases}), encoding="utf-8")
            build_report(run_dir)
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Kịch bản: `hotspot`", report)
            self.assertIn("| hotspot_10 | 300 | 300 | 300 | 299 | 0 | 0 | OK |", report)
            self.assertIn("| oversell_100 | 300 | 300 | 300 | 299 | 0 | 0 | FAIL |", report)
            self.assertIn("| hotspot_10 | 42 | 1234 | 0 | 0 |", report)
            self.assertNotIn("60% danh sách sản phẩm", report)

    def test_retry_report_compares_orders_with_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            stock_ok = {"initial_stock": 1_000_000, "sold": 0, "orders_created": 0, "locust_201": 0,
                        "stock_after": 0, "movements_sum": 0, "ok": True}
            phases = {}
            # Same shape as kaggle_run.retry_integrity (that module only imports inside Kaggle).
            for phase, orders, per_key, ok in (("retry_nokey_50", 800, 2.0, False), ("retry_key_50", 403, 1.008, True)):
                phases[phase] = {"users": 50, "duration_seconds": 90, "exit_code": 1,
                                 "integrity": {**stock_ok, "orders_created": orders},
                                 "idempotency": {"keys_ok": 400, "orders_created": orders,
                                                 "extra_orders": orders - 400, "orders_per_key": per_key, "ok": ok}}
                with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=[
                        "Name", "Request Count", "Failure Count", "Requests/s", "50%", "95%", "99%",
                    ])
                    writer.writeheader()
                    writer.writerow({"Name": "Aggregated", "Request Count": 800, "Failure Count": 0,
                                     "Requests/s": 9, "50%": 30, "95%": 80, "99%": 120})
            (run_dir / "metadata.json").write_text(json.dumps({
                "started_at_utc": "2026-12-08T00:00:00+00:00", "git_commit": "retry-sha",
                "environment": "test fixture", "scenario": "retry", "cpu_count": 4,
                "memory_gb": 30, "java_version": "21", "mysql_version": "8.0",
                "locust_version": "2.32.1", "phases": phases}), encoding="utf-8")
            build_report(run_dir)
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("## Gửi lại cùng Idempotency-Key", report)
            self.assertIn("| retry_nokey_50 | 400 | 800 | 400 | 2.0 | KHÔNG |", report)
            self.assertIn("| retry_key_50 | 400 | 403 | 3 | 1.008 | OK |", report)

    def test_replication_report_shows_lag_backup_restore_and_failover(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            lag = {"samples": 180, "lag_p50_ms": 12.5, "lag_p95_ms": 85.0, "lag_max_ms": 140.2,
                   "catchup_ms": 30, "tables_checked": 9, "different_tables": [], "checksums_match": True}
            stock = {"initial_stock": 1_000_000, "sold": 500, "orders_created": 500, "locust_201": 498,
                     "stock_after": 999_500, "movements_sum": 999_500, "settle_seconds": 3.0, "ok": True}
            phases = {
                "repl_hotspot_100": {"users": 100, "duration_seconds": 60, "exit_code": 0,
                                     "replication": lag, "integrity": stock, "integrity_replica": stock},
                "backup_off_30": {"users": 30, "duration_seconds": 60, "exit_code": 0, "replication": lag},
                "backup_on_30": {"users": 30, "duration_seconds": 60, "exit_code": 0, "replication": lag,
                                 "backup": {"dumps": 12, "avg_seconds": 2.1, "max_seconds": 3.4, "bytes": 2048}},
                "failover_30": {"users": 30, "duration_seconds": 120, "exit_code": 1, "failover": {
                    "kill_after_seconds": 40, "pending_at_promote": 210, "apply_seconds": 2.8,
                    "promote_seconds": 3.1, "api_ready_seconds": 24.5, "rto_seconds": 25.1,
                    "acknowledged_old_primary": 902, "lost_acknowledged_orders": 0, "reused_order_ids": 0,
                    "acknowledged_after_kill": 1500, "ok": True,
                    "stock_integrity": {"products_checked": 100, "inconsistent_products": 0, "ok": True}}},
            }
            for phase, p95 in (("repl_hotspot_100", 300), ("backup_off_30", 40), ("backup_on_30", 45),
                               ("failover_30", 900)):
                with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=[
                        "Name", "Request Count", "Failure Count", "Requests/s", "50%", "95%", "99%",
                    ])
                    writer.writeheader()
                    writer.writerow({"Name": "Aggregated", "Request Count": 1000, "Failure Count": 0,
                                     "Requests/s": 20, "50%": 20, "95%": p95, "99%": p95 * 2})
            (run_dir / "metadata.json").write_text(json.dumps({
                "started_at_utc": "2026-12-15T00:00:00+00:00", "git_commit": "repl-sha",
                "environment": "test fixture", "scenario": "replication", "cpu_count": 4,
                "memory_gb": 30, "java_version": "21", "mysql_version": "8.0",
                "locust_version": "2.32.1", "phases": phases,
                "restore": {"bytes": 4096, "dump_seconds": 1.2, "restore_seconds": 3.5, "orders": 2000,
                            "different_tables": [], "checksums_match": True}}), encoding="utf-8")
            build_report(run_dir)
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("## Replication master–slave", report)
            self.assertIn("| repl_hotspot_100 | 180 | 12.5 | 85.0 | 140.2 | 30 | khớp |", report)
            self.assertIn("| repl_hotspot_100 (replica) | 1000000 | 500 | 500 | 498 | 999500 | 999500 | OK |", report)
            self.assertIn("| backup_on_30 | 12 | 2.1 | 3.4 | 2048 | 40.0 | 45.0 |", report)
            self.assertIn("Khôi phục vào schema trống: 3.5 s.", report)
            self.assertIn("| failover_30 | 40 | 210 | 2.8 | 3.1 | 24.5 | 25.1 | 902 | 0 | 0 | 1500 | OK (100 SP) | OK |", report)
            self.assertIn("`replica_mysqld.log`", report)

    def test_read_replica_report_shows_select_split_outage_and_busy_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            def counts(primary, replica):
                return {"primary": {"catalog_selects": primary, "other_product_selects": 50},
                        "replica": {"catalog_selects": replica, "other_product_selects": 0},
                        "replica_catalog_share": round(replica / (primary + replica), 4)}
            cpu = {"mysqld": 6.0, "mysqld_2": 5.0, "api": 60.0}
            outage = {"kill_at_seconds": 30, "seconds_down": 30.2,
                      "outage": {"catalog": {"requests": 400, "ok": 398, "success_percent": 99.5},
                                 "order": {"requests": 90, "ok": 0, "success_percent": 0.0}},
                      "outside": {"catalog": {"requests": 800, "ok": 800, "success_percent": 100.0}}}
            phases = {
                "mixed_off_100": {"users": 100, "duration_seconds": 90, "read_replica": False,
                                  "statements": counts(120, 0), "cpu_mean_percent": cpu},
                "mixed_on_100": {"users": 100, "duration_seconds": 90, "read_replica": True,
                                 "statements": counts(2, 118), "cpu_mean_percent": cpu},
                "degraded_on_30": {"users": 30, "duration_seconds": 90, "read_replica": True, "outage": outage},
                "busy_on_30": {"users": 30, "duration_seconds": 90, "read_replica": True,
                               "pinning": {"primary": [0], "replica": [1], "api": [2, 3],
                                           "verified": {"primary": True, "replica": True, "api": True}},
                               "statements": counts(0, 5000), "cpu_mean_percent": cpu},
            }
            for phase in phases:
                with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=[
                        "Name", "Request Count", "Failure Count", "Requests/s", "50%", "95%", "99%"])
                    writer.writeheader()
                    writer.writerow({"Name": "POST /api/orders", "Request Count": 100, "Failure Count": 0,
                                     "Requests/s": 5, "50%": 30, "95%": 85, "99%": 120})
                    writer.writerow({"Name": "Aggregated", "Request Count": 1000, "Failure Count": 0,
                                     "Requests/s": 20, "50%": 20, "95%": 90, "99%": 180})
            (run_dir / "metadata.json").write_text(json.dumps({
                "started_at_utc": "2026-12-16T00:00:00+00:00", "git_commit": "rr-sha",
                "environment": "test fixture", "scenario": "read_replica", "cpu_count": 4,
                "memory_gb": 30, "java_version": "21", "mysql_version": "8.0",
                "locust_version": "2.32.1", "phases": phases}), encoding="utf-8")
            build_report(run_dir)
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("| mixed_off_100 | tắt | 120 | 0 | 0.0 | 50 | 6.0 | 5.0 | 60.0 | 90.0 |", report)
            self.assertIn("| mixed_on_100 | bật | 2 | 118 | 98.3 | 50 | 6.0 | 5.0 | 60.0 | 90.0 |", report)
            self.assertIn("| degraded_on_30 | bật | 30 | 30.2 | 400 | 99.5 | 90 | 0.0 | 100.0 |", report)
            self.assertIn("| busy_on_30 | bật | primary [0], replica [1] (đã xác nhận) | 85.0 | None | 0 | 5000 | 6.0 | 5.0 |",
                          report)
            self.assertIn("`degraded_*_events.tsv`", report)

    def test_declared_phase_without_csv_is_not_silently_omitted(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            (run_dir / "metadata.json").write_text(json.dumps({
                "phases": {"smoke": {"users": 5, "duration_seconds": 60}}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "without its Locust CSV"):
                build_report(run_dir)


if __name__ == "__main__":
    unittest.main()
