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

# Metric names the plan lists (plan section 3.4), plus Prometheus' own `up` and `ALERTS`.
KNOWN_METRICS = {
    "up", "ALERTS",
    "http_server_requests_seconds_count", "http_server_requests_seconds_bucket", "http_server_requests_seconds_sum",
    "store_api_errors_total",
    "hikaricp_connections_active", "hikaricp_connections_idle", "hikaricp_connections_pending",
    "hikaricp_connections_max", "hikaricp_connections_timeout_total",
    "hikaricp_connections_acquire_seconds_count", "hikaricp_connections_acquire_seconds_sum",
    "hikaricp_connections_acquire_seconds_max",
    "process_cpu_usage", "jvm_memory_used_bytes", "jvm_gc_pause_seconds_sum", "jvm_gc_pause_seconds_count",
    "tomcat_threads_busy_threads", "tomcat_threads_config_max_threads",
    "store_auth_bulkhead_available", "store_auth_bulkhead_calls_total", "store_auth_bulkhead_wait_seconds_total",
    "cache_gets_total", "store_redis_fallback_total", "store_orders_placed_total", "store_tx_timeouts_total",
    "tasks_scheduled_execution_seconds_count", "tasks_scheduled_execution_seconds_sum",
    "tasks_scheduled_execution_seconds_max",
    "store_readiness", "store_db_reachable", "store_db_probe_seconds_count", "store_db_probe_seconds_sum",
}
# Alert, its `for`, and the most the spec allows from fault to firing (AC-9): see plan section 3.5.
LEVEL_1_ALERTS = {"BackendDown": "10s", "BackendNotReady": "5s", "High5xxRate": "0s", "TokenRevocationFallback": "0s"}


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
        self.panels = [p for p in self.dashboard["panels"] if p["type"] != "row"]

    def test_every_observable_has_a_panel(self):
        # AC-8: O-1 to O-9 of the spec, each at least one panel whose title starts with its code.
        titles = [panel["title"] for panel in self.panels]
        for code in (f"O-{n}" for n in range(1, 10)):
            self.assertTrue(any(title.startswith(code + " ") for title in titles), f"no panel for {code}")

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
        self.rules = alert_rules((MONITORING / "alerts.yml").read_text())

    def test_level_1_alerts_exist_with_their_for(self):
        # AC-9: C-1 to C-4, with the `for` the 30 s budget of plan section 3.5 was computed with.
        found = {name: duration for name, duration, _ in self.rules}
        for name, duration in LEVEL_1_ALERTS.items():
            self.assertIn(name, found)
            self.assertEqual(duration, found[name], name)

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
