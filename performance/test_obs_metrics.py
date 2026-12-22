"""Offline checks of the OBS-01 Kaggle helpers: metrics scraping and the monitoring cost report (AC-14)."""

import csv
import http.server
import tempfile
import threading
import unittest
from pathlib import Path

from performance.obs_metrics import MetricsScraper, parse_exposition, phase_metrics_on, quantile_from_buckets
from performance.obs_report import compare, pairs, write_report

EXPOSITION = """# HELP store_api_errors_total Error responses
# TYPE store_api_errors_total counter
store_api_errors_total{backend="local",code="SERVICE_BUSY",status="503"} 4.0
http_server_requests_seconds_count{method="GET",status="200",uri="/api/products/{id}"} 12.0
jvm_threads_live_threads{backend="local"} 30.0
process_cpu_usage{backend="local"} 0.25
"""


class PhaseNameTest(unittest.TestCase):
    def test_reads_the_metrics_switch_from_the_phase_name(self):
        self.assertTrue(phase_metrics_on("obs_on_1"))
        self.assertFalse(phase_metrics_on("obshot_off_2"))
        self.assertIsNone(phase_metrics_on("stress_100"))
        self.assertIsNone(phase_metrics_on("hotspot_online"))


class ExpositionTest(unittest.TestCase):
    def test_keeps_the_dashboard_families_with_their_labels(self):
        samples = parse_exposition(EXPOSITION)
        names = [name for name, _, _ in samples]
        self.assertIn("store_api_errors_total", names)
        self.assertIn("process_cpu_usage", names)
        self.assertNotIn("jvm_threads_live_threads", names)
        uri = next(labels for name, labels, _ in samples if name.startswith("http_server"))
        self.assertEqual("/api/products/{id}", uri["uri"])

    def test_quantile_matches_prometheus_interpolation(self):
        buckets = [(0.1, 50), (0.2, 90), (0.5, 100), (float("inf"), 100)]
        self.assertAlmostEqual(0.1, quantile_from_buckets(0.5, buckets))
        self.assertAlmostEqual(0.35, quantile_from_buckets(0.95, buckets))   # 0.2 + 0.3 * 5/10
        self.assertIsNone(quantile_from_buckets(0.95, [(float("inf"), 0)]))


class ScraperTest(unittest.TestCase):
    def test_scrapes_a_metrics_endpoint_into_a_csv(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = EXPOSITION.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "obs_on_1_metrics.csv"
                scraper = MetricsScraper(path, url=f"http://127.0.0.1:{server.server_port}/", interval=0.2)
                scraper.start()
                threading.Event().wait(0.5)
                stats = scraper.stop()
                with path.open(encoding="utf-8") as stream:
                    rows = list(csv.DictReader(stream))
        finally:
            server.shutdown()
        self.assertGreaterEqual(stats["scrapes"], 2)
        self.assertEqual(0, stats["failures"])
        self.assertIn("store_api_errors_total", {row["name"] for row in rows})


class ReportTest(unittest.TestCase):
    HEADER = ["Type", "Name", "Request Count", "Failure Count", "Requests/s", "95%"]

    def write_phase(self, directory, phase, p95, rps, cpu):
        with (directory / f"{phase}_stats.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(self.HEADER)
            writer.writerow(["GET", "GET /api/products", 900, 0, rps, p95])
            writer.writerow(["", "Aggregated", 1000, 0, rps, p95])
        with (directory / f"{phase}_resources.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["elapsed_s", "system_cpu_percent", "api_cpu_percent"])
            writer.writerow([2.0, 10, 999])   # warm-up sample, ignored
            writer.writerow([8.0, 50, cpu])
            writer.writerow([10.0, 50, cpu])

    def test_pairs_off_and_on_phases_by_base_and_index(self):
        found = pairs(["obs_on_1", "obs_off_1", "obs_off_2", "stress_100", "obshot_off_1", "obshot_on_1"])
        self.assertEqual({("obs", 1, "obs_off_1", "obs_on_1"), ("obshot", 1, "obshot_off_1", "obshot_on_1")},
                         set(found))

    def test_compare_applies_the_ac14_limits(self):
        off = {"p95_ms": 100.0, "rps": 200.0}
        self.assertTrue(compare(off, {"p95_ms": 104.0, "rps": 195.0}, 200.0, 203.0)["pass"])
        result = compare(off, {"p95_ms": 110.0, "rps": 200.0}, 200.0, 200.0)
        self.assertFalse(result["pass"])
        self.assertEqual(10.0, result["p95_increase_percent"])
        self.assertFalse(compare(off, {"p95_ms": 100.0, "rps": 200.0}, 200.0, 210.0)["checks"]["cpu"])

    def test_writes_the_report_for_each_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            run_dir = Path(directory)
            self.write_phase(run_dir, "obs_off_1", 120, 210.0, 280.0)
            self.write_phase(run_dir, "obs_on_1", 123, 207.0, 283.0)
            rows = write_report(run_dir)
            report = (run_dir / "OBS_REPORT.md").read_text(encoding="utf-8")
        self.assertEqual(1, len(rows))
        self.assertEqual(280.0, rows[0]["cpu_off"])
        self.assertTrue(rows[0]["pass"])
        self.assertIn("| obs #1 | 120 | 123 | 2.5% |", report)
        self.assertIn("**ĐẠT**", report)


if __name__ == "__main__":
    unittest.main()
