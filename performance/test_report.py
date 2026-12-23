"""Small offline check for the CSV-to-report converter."""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # kaggle_run imports `report` as a sibling

from performance.kaggle_run import (DB_TIMEOUT_PHASES, DB_WAIT_PHASES, SCENARIOS, db_timeouts_report,  # noqa: E402
                                    db_timeouts_result, db_wait_report, db_wait_result, db_wait_timeout_ms,
                                    phase_locustfile, shares_one_sku)
from performance.report import build_report  # noqa: E402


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

    def test_capacity_is_the_highest_level_below_the_first_failing_one(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            # login p95 crosses its limit at 500 users; 600 passes again by chance and must not count.
            login_p95 = {"stress_300": 200, "stress_400": 400, "stress_500": 1900, "stress_600": 450, "recover_300": 210}
            names = ["GET /api/products", "GET /api/products/{id}", "GET /api/orders/me", "POST /api/orders"]
            for phase, login in login_p95.items():
                with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(["Name", "Request Count", "Failure Count", "Requests/s", "50%", "95%", "99%"])
                    for name in names:
                        writer.writerow([name, 100, 0, 10, 5, 20, 30])
                    writer.writerow(["POST /api/auth/login", 100, 0, 10, 100, login, login])
                    writer.writerow(["Aggregated", 500, 0, 50, 5, 100, 200])
                (run_dir / f"{phase}_resources.csv").write_text(
                    "elapsed_s,system_cpu_percent,locust_cpu_percent\n2.0,10,99\n12.0,80,40\n14.0,90,50\n",
                    encoding="utf-8")
            (run_dir / "metadata.json").write_text(json.dumps({
                "scenario": "stress_1000", "started_at_utc": "t", "git_commit": "sha", "environment": "fixture",
                "cpu_count": 4, "memory_gb": 30, "java_version": "21", "mysql_version": "8", "locust_version": "2",
                "phases": {phase: {"users": int(phase.split("_")[1]), "duration_seconds": 90, "exit_code": 0}
                           for phase in login_p95}}), encoding="utf-8")
            build_report(run_dir)
            report = (run_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("**400 user**", report)
            self.assertIn("| stress_500 | 500 | 100 | 20 | 20 | 20 | 20 | 1900 | 85 | 45 | KHÔNG |", report)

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


class DbWaitTest(unittest.TestCase):
    """INFRA-01: comparing how long a request may wait for a pool connection."""

    @staticmethod
    def write_phase(run_dir, phase, requests, failures):
        with (run_dir / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Type", "Name", "Request Count", "Failure Count"])
            writer.writerow(["", "Aggregated", requests, sum(failures.values())])
        with (run_dir / f"{phase}_failures.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Method", "Name", "Error", "Occurrences"])
            for error, count in failures.items():
                writer.writerow(["POST", "POST /api/orders (hotspot)", f"CatchResponseError('{error}')", count])

    def report(self, refused_percent):
        """Report of a run whose 100-user phases refused the given percentages, keyed by timeout."""
        phases = {f"dbwait_{timeout}_100_1": {
            "users": 100, "integrity": {"ok": True},
            "db_wait": {"connection_timeout_ms": timeout, "requests": 1000, "refused_503": 0,
                        "refused_percent": percent, "other_failures": 0, "orders_per_second": 45.0},
        } for timeout, percent in refused_percent.items()}
        with tempfile.TemporaryDirectory() as directory:
            chosen = db_wait_report(Path(directory), phases)
            return chosen, (Path(directory) / "DB_WAIT_REPORT.md").read_text(encoding="utf-8")

    def test_phases_cover_every_timeout_evenly(self):
        self.assertEqual(DB_WAIT_PHASES, SCENARIOS["db_wait"]["phases"])
        runs = [(db_wait_timeout_ms(phase), users) for phase, users, _ in DB_WAIT_PHASES]
        for timeout in (30000, 3000, 5000):
            self.assertEqual(2, runs.count((timeout, 100)))
            self.assertEqual(1, runs.count((timeout, 200)))
        for phase, users, _ in DB_WAIT_PHASES:
            self.assertEqual(str(users), phase.split("_")[2])

    def test_separates_refused_orders_from_other_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            self.write_phase(run_dir, "dbwait_3000_100_1", 1000,
                             {"server_error 503 SERVICE_BUSY": 40, "server_error 500 DATABASE_ERROR": 2})
            result = db_wait_result(run_dir, "dbwait_3000_100_1", orders_created=960, seconds=60)
        self.assertEqual({"connection_timeout_ms": 3000, "requests": 1000, "refused_503": 40,
                          "refused_percent": 4.0, "other_failures": 2, "orders_per_second": 16.0}, result)

    def test_choice_follows_the_rule_fixed_before_measuring(self):
        self.assertEqual(3000, self.report({30000: 0.0, 3000: 5.0, 5000: 0.0})[0])
        self.assertEqual(5000, self.report({30000: 0.0, 3000: 5.1, 5000: 0.9})[0])
        self.assertEqual(3000, self.report({30000: 0.0, 3000: 20.0, 5000: 1.0})[0])
        chosen, text = self.report({30000: 0.0})
        self.assertIsNone(chosen)
        self.assertNotIn("Quy tắc", text)


class DbTimeoutsTest(unittest.TestCase):
    """INFRA-01, AC-6 and AC-7: before and after all three limits."""

    @staticmethod
    def phases(**changes):
        """A run that passes, with some phase results changed."""
        phases = {}
        for phase, users, _ in DB_TIMEOUT_PHASES:
            hot = phase.startswith("hot_")
            row = {"requests": 1000, "p95_ms": 110.0, "refused_503": 0, "other_failures": 0, "pool_timeouts": 0.0,
                   "orders_per_second": 33.0 if hot else None, "stock_ok": True if hot else None}
            phases[phase] = {"users": users, "db_timeouts": {**row, **changes.get(phase, {})}}
        return phases

    def verdict(self, phases):
        with tempfile.TemporaryDirectory() as directory:
            passed = db_timeouts_report(Path(directory), phases)
            return passed, (Path(directory) / "DB_TIMEOUTS_REPORT.md").read_text(encoding="utf-8")

    def test_only_hot_phases_share_a_sku(self):
        self.assertEqual("locustfile_hotspot.py", phase_locustfile("db_timeouts", "hot_after_1").name)
        self.assertEqual("locustfile.py", phase_locustfile("db_timeouts", "mix_after_1").name)
        self.assertTrue(shares_one_sku("db_timeouts", "hot_after_1"))
        self.assertFalse(shares_one_sku("db_timeouts", "mix_after_1"))
        self.assertTrue(shares_one_sku("db_wait", "dbwait_3000_100_1"))
        self.assertFalse(shares_one_sku("stress", "stress_100"))

    def test_an_unchanged_run_passes(self):
        passed, report = self.verdict(self.phases())
        self.assertEqual({"AC-6": True, "AC-7": True}, passed)
        self.assertIn("| `hot_after_1` | 1000 | 110 | 0 | 0 | 0.0 | 33.0 | có |", report)

    def test_mixed_load_allows_no_new_error_and_no_pool_timeout(self):
        for change in ({"other_failures": 1}, {"refused_503": 1}, {"pool_timeouts": 1.0}, {"pool_timeouts": None},
                       {"p95_ms": 140.0}):
            self.assertFalse(self.verdict(self.phases(mix_after_1=change))[0]["AC-6"], change)
        self.assertTrue(self.verdict(self.phases(mix_after_1={"p95_ms": 120.0}))[0]["AC-6"])

    def test_one_sku_allows_refused_orders_but_nothing_else(self):
        self.assertTrue(self.verdict(self.phases(hot_after_1={"refused_503": 90, "orders_per_second": 30.0}))[0]["AC-7"])
        for change in ({"other_failures": 1}, {"stock_ok": False}, {"orders_per_second": 20.0}):
            self.assertFalse(self.verdict(self.phases(hot_after_1=change))[0]["AC-7"], change)

    def test_an_unfinished_run_has_no_verdict(self):
        phases = self.phases()
        del phases["hot_before_2"]
        self.assertEqual({"AC-6": True, "AC-7": None}, self.verdict(phases)[0])

    def test_reads_locust_and_pool_numbers_of_a_phase(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            with (run_dir / "hot_after_1_stats.csv").open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows([["Name", "Request Count", "Failure Count", "95%"],
                                              ["Aggregated", 1800, 21, 3300]])
            with (run_dir / "hot_after_1_failures.csv").open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows([["Method", "Name", "Error", "Occurrences"],
                                              ["POST", "x", "CatchResponseError('server_error 503 SERVICE_BUSY')", 20],
                                              ["POST", "x", "CatchResponseError('server_error 500 DATABASE_ERROR')", 1]])
            with (run_dir / "hot_after_1_metrics.csv").open("w", encoding="utf-8", newline="") as stream:
                name = "hikaricp_connections_timeout_total"
                csv.writer(stream).writerows([["elapsed_s", "scrape_ms", "name", "labels", "value"],
                                              [0, 1, name, '{"pool": "HikariPool-1"}', 3],
                                              [5, 1, name, '{"pool": "HikariPool-1"}', 20],
                                              [5, 1, name, '{"pool": "readiness-probe"}', 7]])
            row = db_timeouts_result(run_dir, "hot_after_1", 60, {"orders_created": 1980, "ok": True})
        self.assertEqual({"requests": 1800, "p95_ms": 3300.0, "refused_503": 20, "other_failures": 1,
                          "pool_timeouts": 20.0, "orders_per_second": 33.0, "stock_ok": True}, row)


if __name__ == "__main__":
    unittest.main()
