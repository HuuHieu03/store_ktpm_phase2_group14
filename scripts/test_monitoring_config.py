"""Static checks of the monitoring setup of OBS-01 (dashboard, alert rules, Prometheus, Nginx, overlay).

Runs without Docker, in CI: python3 -m unittest discover -s scripts -p 'test_*.py'
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONITORING = ROOT / "docker" / "monitoring"
DASHBOARD = MONITORING / "grafana" / "dashboards" / "store-overview.json"

# What the backends export (application.yml, management.metrics.enable), plus Prometheus' own `up` and `ALERTS`.
KNOWN_METRICS = {
    "up", "ALERTS",
    "http_server_requests_seconds_count", "http_server_requests_seconds_bucket",
    "hikaricp_connections_pending", "hikaricp_connections_timeout_total",
    "process_cpu_usage", "jvm_memory_used_bytes", "jvm_memory_max_bytes", "jvm_gc_pause_seconds_sum",
    "cache_gets_total", "tasks_scheduled_execution_seconds_count",
    "store_api_errors_total", "store_auth_bulkhead_calls_total", "store_data_mismatch", "store_human_check_total",
    "store_orders_placed_total", "store_readiness", "store_redis_fallback_total", "store_tx_timeouts_total",
}
# The seven alerts of docs/yeu-cau-va-chi-so.md section 5.4 with their `for`. The 30 s budget from fault to firing
# (AC-9) was computed with the first three.
ALERTS = {"BackendDown": "10s", "BackendNotReady": "5s", "TokenRevocationFallback": "0s", "High5xxRate": "0s",
          "DataMismatch": "0s", "SlowBrowsing": "5m", "DbPoolExhausted": "30s"}


def metric_names(expression):
    """Names directly followed by a label selector, e.g. rate(foo_total{job="api"}[1m]) -> {foo_total}."""
    return set(re.findall(r"\b([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(?=\{)", expression))


def alert_rules(text):
    """(alert name, for, expression) of a Prometheus rule file, without a YAML library."""
    rules = []
    for block in re.split(r"\n\s*- alert: ", text)[1:]:
        name = block.split("\n", 1)[0].strip()
        duration = re.search(r"\n\s*for: (\S+)", block)
        expression = re.search(r"\n\s*expr: (\|\n(?:\s{10,}.*\n?)+|.+)", block)
        rules.append((name, duration.group(1) if duration else None,
                      expression.group(1).replace("|", "", 1) if expression else ""))
    return rules


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.dashboard = json.loads(DASHBOARD.read_text(encoding="utf-8"))
        self.main = [p for p in self.dashboard["panels"] if p["type"] != "row"]
        self.rows = [p for p in self.dashboard["panels"] if p["type"] == "row"]
        self.panels = self.main + [p for row in self.rows for p in row["panels"]]

    def test_one_screen_of_eleven_panels_and_six_folded_away(self):
        # docs/yeu-cau-va-chi-so.md, 5.1 and 5.2. A new panel has to replace one, or that agreement changes first.
        numbers = sorted(int(panel["title"].split(".")[0]) for panel in self.main)
        self.assertEqual(list(range(1, 12)), numbers)
        self.assertEqual([True], [row["collapsed"] for row in self.rows])
        self.assertEqual(6, len(self.rows[0]["panels"]))

    def test_panels_use_the_provisioned_datasource_and_filter_by_backend(self):
        variable = self.dashboard["templating"]["list"][0]
        self.assertEqual("backend", variable["name"])
        for panel in self.panels:
            self.assertEqual("prometheus", panel["datasource"]["uid"], panel["title"])
            for target in panel["targets"]:
                self.assertTrue(target["expr"], panel["title"])

    def test_queries_only_use_known_metrics(self):
        for panel in self.panels:
            for target in panel["targets"]:
                unknown = metric_names(target["expr"]) - KNOWN_METRICS
                self.assertFalse(unknown, f"{panel['title']}: unknown metrics {unknown}")

    def test_provisioning_points_at_the_dashboard_folder_and_fixed_datasource(self):
        datasource = (MONITORING / "grafana" / "provisioning" / "datasources" / "prometheus.yml").read_text()
        provider = (MONITORING / "grafana" / "provisioning" / "dashboards" / "dashboards.yml").read_text()
        overlay = (ROOT / "compose.monitoring.yaml").read_text()
        self.assertIn("uid: prometheus", datasource)
        self.assertIn("path: /etc/grafana/dashboards", provider)
        self.assertIn("./docker/monitoring/grafana/dashboards:/etc/grafana/dashboards:ro", overlay)


class AlertRulesTest(unittest.TestCase):
    def setUp(self):
        self.rules = alert_rules((MONITORING / "alerts.yml").read_text(encoding="utf-8"))

    def test_the_agreed_alerts_and_no_others(self):
        self.assertEqual(ALERTS, {name: duration for name, duration, _ in self.rules})

    def test_every_alert_says_what_to_do(self):
        text = (MONITORING / "alerts.yml").read_text(encoding="utf-8")
        self.assertEqual(len(self.rules), len(re.findall(r"\n\s*action: \"\S", text)))

    def test_alerts_only_use_known_metrics(self):
        for name, _, expression in self.rules:
            self.assertTrue(expression.strip(), name)
            unknown = metric_names(expression) - KNOWN_METRICS
            self.assertFalse(unknown, f"{name}: unknown metrics {unknown}")

    def test_parser_reads_multiline_expressions(self):
        rules = alert_rules("groups:\n  - name: g\n    rules:\n      - alert: A\n        expr: |\n"
                            "          sum(rate(x_total{a=\"b\"}[1m]))\n            / sum(rate(y_total{}[1m]))\n"
                            "        for: 0s\n")
        self.assertEqual([("A", "0s")], [(name, duration) for name, duration, _ in rules])
        self.assertEqual({"x_total", "y_total"}, metric_names(rules[0][2]))


class ExportedMetricsTest(unittest.TestCase):
    def test_everything_is_off_unless_listed_and_the_switch_covers_the_list(self):
        # AC-14: APP_METRICS_ENABLED=false must leave nothing on, or the cost measurement compares nothing.
        text = (ROOT / "src" / "main" / "resources" / "application.yml").read_text(encoding="utf-8")
        block = re.search(r"\n  metrics:\n    enable:\n((?:      .*\n)+)", text).group(1)
        entries = dict(re.findall(r"^      ([a-z.]+): (\S+)$", block, re.MULTILINE))
        self.assertEqual("false", entries.pop("all"))
        self.assertTrue(entries)
        self.assertEqual({"${APP_METRICS_ENABLED:true}"}, set(entries.values()))
        for metric in KNOWN_METRICS - {"up", "ALERTS"}:
            self.assertTrue(any(metric.startswith(name.replace(".", "_")) for name in entries), metric)


class ScrapeAndExposureTest(unittest.TestCase):
    def test_prometheus_scrapes_both_backends_on_the_management_port_every_5s(self):
        config = (MONITORING / "prometheus.yml").read_text()
        self.assertRegex(config, r"scrape_interval: 5s")
        self.assertRegex(config, r"evaluation_interval: 5s")
        self.assertIn("metrics_path: /actuator/prometheus", config)
        self.assertIn('"api-1:8081", "api-2:8081"', config)

    def test_nginx_blocks_actuator_and_sets_the_request_id(self):
        # AC-10 to AC-13
        nginx = "".join((ROOT / "docker" / name).read_text() for name in ("nginx.conf", "nginx/site.conf"))
        self.assertRegex(nginx, r"location \^~ /actuator/ \{\s*return 404;")
        self.assertIn("proxy_set_header X-Request-Id $request_id;", nginx)
        self.assertIn("add_header X-Request-Id $request_id always;", nginx)
        self.assertIn("rid=$request_id upstream=$upstream_addr", nginx)
        self.assertNotRegex(nginx, r"server\s+\S+:8081")   # the management port is never an upstream

    def test_monitoring_ports_listen_on_localhost_only(self):
        overlay = (ROOT / "compose.monitoring.yaml").read_text()
        ports = re.findall(r'-\s*"([^"]+):(\d+)"', overlay)
        self.assertTrue(ports)
        for published, _ in ports:
            self.assertTrue(published.startswith("127.0.0.1:"), published)

    def test_backend_healthcheck_uses_readiness(self):
        compose = (ROOT / "compose.yaml").read_text()
        self.assertIn("http://127.0.0.1:8081/actuator/health/readiness", compose)


if __name__ == "__main__":
    unittest.main()
