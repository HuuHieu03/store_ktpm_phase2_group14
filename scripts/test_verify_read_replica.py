"""Offline checks of verify_read_replica.py: the parts that decide pass or fail, without Docker."""
import io
from contextlib import redirect_stdout
import unittest

import verify_read_replica as script


class FakeCompose:
    def __init__(self, counts):
        self.counts = counts

    def sql(self, server, query):
        return "" if query.startswith("TRUNCATE") else str(self.counts[server])


class FakeStore:
    """Answers GET product with the prices in `answers`, one per call; the last one repeats."""

    def __init__(self, answers=None):
        self.answers = list(answers or [])
        self.product = {"id": 7}
        self.prices = []

    def set_price(self, price):
        self.prices.append(price)
        self.answers = [price if value == "new" else value for value in self.answers]

    def call(self, method, path, body=None, token=None, headers=None):
        price = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return 200, {"price": price}, 1.0


class VerifyReadReplicaTest(unittest.TestCase):
    def test_catalog_check_fails_when_too_few_reads_reach_the_replica(self):
        store = FakeStore([1])
        with redirect_stdout(io.StringIO()):
            result = script.check_catalog_reads_on_replica(store, FakeCompose({"mysql": 5, "mysql-replica": 95}), 3)
        self.assertEqual(result["replica_share"], 0.95)
        with self.assertRaisesRegex(RuntimeError, "Only 80% of catalog SELECTs"):
            script.check_catalog_reads_on_replica(store, FakeCompose({"mysql": 20, "mysql-replica": 80}), 3)

    def test_price_visibility_counts_a_read_that_goes_back_to_the_old_price(self):
        store = FakeStore([100, "new", 100, "new"])
        waits, stale = script.measure_price_visibility(store, 1)
        self.assertEqual(stale, 1)
        self.assertEqual(len(waits), 1)
        self.assertLess(waits[0], 1000)

    def test_summary_reports_max_and_p95(self):
        self.assertEqual(script.summarize(list(range(1, 101))), {"max_ms": 100, "p95_ms": 95})
        self.assertEqual(script.summarize([]), {})


if __name__ == "__main__":
    unittest.main()
