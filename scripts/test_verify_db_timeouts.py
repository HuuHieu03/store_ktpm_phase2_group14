"""Unit tests of the pure helpers of verify_db_timeouts.py (no Docker needed)."""
import unittest

import verify_db_timeouts as v


def sample(status, seconds, code="", retry_after=None):
    return {"status": status, "seconds": seconds, "code": code, "retry_after": retry_after}


READ = sample(500, 3.0, "DATABASE_ERROR")
ORDER = sample(503, 3.0, "SERVICE_BUSY", "1")
HEALTH = sample(200, 0.01)


class ProjectGuardTest(unittest.TestCase):
    def test_only_its_own_projects_may_be_removed(self):
        self.assertEqual("dbtimeouts-0123abcd", v.own_project("dbtimeouts-0123abcd"))
        for name in ("single-store-team", "", "dbtimeouts-", "dbtimeouts-0123abcd-x", "x-dbtimeouts-0123abcd"):
            with self.assertRaises(ValueError):
                v.own_project(name)


class SummaryTest(unittest.TestCase):
    def test_counts_statuses_and_percentiles(self):
        rows = [sample(200, index / 100) for index in range(1, 100)] + [READ]
        result = v.summarize(rows)
        self.assertEqual((100, 0.51, 0.96, 3.0), (result["n"], result["p50"], result["p95"], result["max"]))
        self.assertEqual({"200": 99, "500 DATABASE_ERROR": 1}, result["statuses"])

    def test_no_samples(self):
        self.assertEqual(0, v.summarize([])["n"])


class KillTest(unittest.TestCase):
    def test_fast_errors_of_the_agreed_kind_pass(self):
        self.assertEqual([], v.judge_kill([READ], [ORDER], [HEALTH]))

    def test_slow_or_gateway_answers_fail(self):
        problems = v.judge_kill([sample(504, 30.0)], [ORDER], [HEALTH])
        self.assertEqual(2, len(problems))

    def test_refused_order_needs_retry_after(self):
        self.assertIn("an order was refused without Retry-After",
                      v.judge_kill([READ], [sample(503, 3.0, "SERVICE_BUSY")], [HEALTH]))

    def test_nothing_measured_is_not_a_pass(self):
        self.assertEqual(3, len(v.judge_kill([], [], [])))

    def test_health_must_stay_fast(self):
        self.assertEqual(1, len(v.judge_kill([READ], [ORDER], [sample(200, 2.0)])))


class PauseTest(unittest.TestCase):
    BACK = {"api-1": 4.0, "api-2": 5.0}

    def test_answers_within_budget_pass_whatever_their_status(self):
        self.assertEqual([], v.judge_pause([sample(201, 0.1), sample(503, 15.1, "SERVICE_BUSY")], self.BACK))

    def test_client_timeouts_gateway_errors_and_late_recovery_fail(self):
        self.assertEqual(2, len(v.judge_pause([sample("TimeoutError", 75.0)], self.BACK)))
        self.assertEqual(1, len(v.judge_pause([sample(504, 1.0)], self.BACK)))
        self.assertEqual(1, len(v.judge_pause([READ], {"api-1": 4.0, "api-2": None})))


class AnswerTest(unittest.TestCase):
    def test_an_order_caught_by_the_freeze_must_be_answered_in_time(self):
        self.assertEqual([], v.judge_answers([ORDER, sample(500, 15.1, "DATABASE_ERROR")]))
        self.assertEqual(["1 answers took more than 20 s"],
                         v.judge_answers([ORDER, sample(500, 25.1, "DATABASE_ERROR")]))


class ReplayTest(unittest.TestCase):
    def test_one_order_per_key(self):
        self.assertEqual([], v.judge_replay(20, 20, 320, 320, v.START_STOCK - 320))

    def test_duplicates_lost_orders_and_wrong_stock_fail(self):
        self.assertEqual(1, len(v.judge_replay(20, 20, 320, 321, v.START_STOCK - 321)))
        self.assertEqual(1, len(v.judge_replay(20, 20, 320, 320, v.START_STOCK - 321)))
        self.assertEqual(1, len(v.judge_replay(19, 20, 304, 304, v.START_STOCK - 304)))


class PlanTest(unittest.TestCase):
    def test_every_step_runs_once_and_is_reported(self):
        self.assertEqual(sorted(v.STEPS), sorted(step for group in v.GROUPS for step in group))
        self.assertEqual(set(v.STEPS), set(v.FUNCTIONS))
        results = {step: {"problems": [], "latency": {}, "facts": {}} for step in v.STEPS}
        results["lock"]["problems"] = ["too slow"]
        report = v.render(results, "sha", "now")
        self.assertIn("| `lock` | AC-8 | **Không đạt**: too slow |", report)
        self.assertIn("| `kill_old` | so sánh | Chỉ để so |", report)


if __name__ == "__main__":
    unittest.main()
