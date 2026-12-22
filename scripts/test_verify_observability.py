"""Unit tests of the pure helpers of verify_observability.py (no Docker needed)."""
import unittest

import verify_observability as v

NGINX = ('172.20.0.1 [2026-12-21T15:09:35+00:00] "GET /api/products/9 HTTP/1.1" 404 210 '
         'rid=e6807533e7c40fd74479cceeb00d2f17 upstream=172.20.0.5:8080 ustatus=404 urt=0.004 rt=0.004')
RETRIED = ('172.20.0.1 [2026-12-21T15:09:35+00:00] "GET /api/products HTTP/1.1" 200 99 '
           'rid=aa upstream=172.20.0.6:8080, 172.20.0.5:8080 ustatus=502, 200 urt=0.001, 0.010 rt=0.012')
BLOCKED = ('172.20.0.1 [2026-12-21T15:09:35+00:00] "GET /actuator/health HTTP/1.1" 404 153 '
           'rid=bb upstream=- ustatus=- urt=- rt=0.000')


class NginxLineTest(unittest.TestCase):
    def test_reads_id_backend_and_timings(self):
        line = v.parse_nginx_line(NGINX)
        self.assertEqual("e6807533e7c40fd74479cceeb00d2f17", line["rid"])
        self.assertEqual(404, line["status"])
        self.assertEqual(["172.20.0.5:8080"], line["upstreams"])
        self.assertEqual("0.004", line["urt"])

    def test_a_retried_request_names_both_backends(self):
        self.assertEqual(["172.20.0.6:8080", "172.20.0.5:8080"], v.parse_nginx_line(RETRIED)["upstreams"])

    def test_a_request_answered_by_nginx_has_no_backend(self):
        self.assertEqual([], v.parse_nginx_line(BLOCKED)["upstreams"])

    def test_backend_lines_are_not_nginx_lines(self):
        backend = ("2026-12-21T15:09:35.407Z  INFO 1 --- [single-store-service] [nio-8080-exec-2] "
                   "[api-1,e6807533e7c40fd74479cceeb00d2f17] vn.edu.sales.api.errors : status=404 code=X")
        self.assertIsNone(v.parse_nginx_line(backend))


class MetricSumTest(unittest.TestCase):
    TEXT = """# HELP store_redis_fallback_total x
store_redis_fallback_total{backend="api-1",component="rate_limit"} 2.0
store_redis_fallback_total{backend="api-1",component="token_revocation"} 3.0
http_server_requests_seconds_count{uri="/api/products/{id}",status="200"} 5.0
"""

    def test_sums_matching_samples(self):
        self.assertEqual(5.0, v.metric_sum(self.TEXT, "store_redis_fallback_total"))
        self.assertEqual(3.0, v.metric_sum(self.TEXT, "store_redis_fallback_total", component="token_revocation"))
        self.assertEqual(0.0, v.metric_sum(self.TEXT, "store_redis_fallback_total", component="product_cache"))

    def test_label_values_may_hold_braces(self):
        self.assertEqual(5.0, v.metric_sum(self.TEXT, "http_server_requests_seconds_count", uri="/api/products/{id}"))


class AlertStatesTest(unittest.TestCase):
    ANSWER = {"data": {"alerts": [
        {"labels": {"alertname": "BackendDown", "instance": "api-2:8081"}, "state": "pending"},
        {"labels": {"alertname": "BackendNotReady", "backend": "api-1"}, "state": "firing"},
        {"labels": {"alertname": "BackendNotReady", "backend": "api-2"}, "state": "pending"},
    ]}}

    def test_firing_wins_over_pending_for_the_same_alert(self):
        self.assertEqual({"BackendDown": "pending", "BackendNotReady": "firing"}, v.alert_states(self.ANSWER))

    def test_filters_by_labels(self):
        self.assertEqual({"BackendNotReady": "pending"}, v.alert_states(self.ANSWER, backend="api-2"))
        self.assertEqual({}, v.alert_states({"data": {"alerts": []}}))


class PersonalDataTest(unittest.TestCase):
    def test_finds_emails_and_jwts(self):
        text = "user a.b@example.test logged in with eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhIn0.sig"
        found = v.personal_data(text)
        self.assertIn("a.b@example.test", found)
        self.assertTrue(any(item.startswith("eyJ") for item in found))

    def test_request_ids_and_metric_names_are_not_personal(self):
        self.assertEqual([], v.personal_data('[api-1,e6807533e7c40fd74479cceeb00d2f17] store_api_errors_total{code="X"} 1'))


class QueriesPerMinuteTest(unittest.TestCase):
    def test_subtracts_the_reading_itself(self):
        self.assertEqual(24.0, v.queries_per_minute(1000, 1121, 300))


class PerMinuteFromTest(unittest.TestCase):
    def test_counts_only_the_given_hosts_and_event(self):
        before = {("172.20.0.4", "statement/sql/select"): 100, ("127.0.0.1", "statement/sql/select"): 50}
        after = {("172.20.0.4", "statement/sql/select"): 112, ("172.20.0.5", "statement/sql/select"): 12,
                 ("127.0.0.1", "statement/sql/select"): 74}
        self.assertEqual(24.0, v.per_minute_from(before, after, ["172.20.0.4", "172.20.0.5"],
                                                 "statement/sql/select", 60))


class IdCheckTest(unittest.TestCase):
    def test_body_must_repeat_the_header(self):
        good = {"header": "e6807533e7c40fd74479cceeb00d2f17", "body": "e6807533e7c40fd74479cceeb00d2f17"}
        nginx_502 = {"header": "e6807533e7c40fd74479cceeb00d2f17", "body": None}
        mismatch = {"header": "e6807533e7c40fd74479cceeb00d2f17", "body": "other"}
        missing = {"header": None, "body": None}
        self.assertEqual([mismatch, missing], v.check_ids([good, nginx_502, mismatch, missing]))


if __name__ == "__main__":
    unittest.main()
