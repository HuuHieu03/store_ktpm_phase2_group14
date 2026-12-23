"""Unit tests for kaggle_milestones.py that need no Kaggle machine: python -m unittest performance.test_milestones"""
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # kaggle_milestones imports kaggle_run as a sibling

import kaggle_milestones as milestones  # noqa: E402


def result(value):
    phase = {"ok_per_second": value, "failed_percent": 0.0, "api_cpu_ms_per_request": 1.5, "statements_per_request": 2.0,
             "db_cpu_ms_per_request": 0.5}
    phase.update({label: {"p50": 1, "p95": 2, "p99": 3, "failed": 0} for label in milestones.LABELS.values()})
    return {"startup_seconds": 9.5, "phases": {name: phase for name, _, _ in milestones.PHASES[1:]},
            "admin_orders": {"p50": 4.0, "p95": 5.0, "statements_per_request": 3.0}, "flash_list": None,
            "stock_mismatches": 0}


class MilestonesTest(unittest.TestCase):
    def test_smoke_and_full_run_measure_the_same_phases(self):
        self.assertEqual([phase[0] for phase in milestones.PHASES], [phase[0] for phase in milestones.SMOKE_PHASES])

    def test_report_keeps_one_row_per_version_and_shows_a_failed_one(self):
        metadata = {"started_at_utc": "t", "cpu_count": 4, "memory_gb": 30, "order": "forward"}
        text = milestones.report({"baseline": result(180.5), "final": {"error": "RuntimeError: a|b\nmore"}}, metadata)
        for block in text.split("## ")[1:]:
            lines = [line for line in block.splitlines() if line.startswith("|")]
            header, _, baseline, failed = lines
            self.assertEqual(header.count("|"), baseline.count("|"))
            self.assertIn("180.5", baseline)
            self.assertIn("lỗi: RuntimeError: a/b", failed)
        self.assertIn("| 0 |", text)      # no stock mismatch
        self.assertIn("–", text)          # no Flash Sale in the first version

    def test_every_version_is_in_the_history_oldest_first(self):
        root = Path(__file__).resolve().parents[1]
        commits = [commit for _, commit, _ in milestones.MILESTONES]
        if subprocess.run(["git", "cat-file", "-e", commits[0]], cwd=root, capture_output=True).returncode:
            self.skipTest("shallow clone")
        for older, newer in zip(commits, commits[1:]):
            check = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=root)
            self.assertEqual(0, check.returncode, f"{older} is not before {newer}")


if __name__ == "__main__":
    unittest.main()
