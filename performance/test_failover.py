"""Offline check of how the replication runner turns a failover into RTO and RPO numbers."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # kaggle_run imports `report` as a sibling

from performance.kaggle_run import cpu_set, failover_result, gtid_count  # noqa: E402


def write_acks(directory, acks):
    path = Path(directory) / "acks.tsv"
    path.write_text("".join(f"{order_id}\t{at}\n" for order_id, at in acks), encoding="utf-8")
    return path


class FailoverResultTest(unittest.TestCase):
    def test_counts_transactions_in_gtid_sets(self):
        self.assertEqual(gtid_count(""), 0)
        self.assertEqual(gtid_count("3e11fa47-71ca-11e1-9e33-c80aa9429562:1-5:9"), 6)
        self.assertEqual(gtid_count("aaa:1-3,\\nbbb:7"), 4)

    def test_reads_cpu_lists_the_way_proc_writes_them(self):
        self.assertEqual(cpu_set("2-11"), frozenset(range(2, 12)))
        self.assertEqual(cpu_set("0"), frozenset({0}))
        self.assertEqual(cpu_set("0-1,4,6-7"), frozenset({0, 1, 4, 6, 7}))

    def test_lost_orders_whose_ids_were_reused_are_not_hidden(self):
        # First Kaggle run: orders 4289-4498 were acknowledged, missing on the promoted replica, and the new
        # primary handed the same ids out again. Checking presence after the new API wrote would say "0 lost".
        old = [(order_id, 100 + order_id / 1000) for order_id in range(4000, 4499)]
        new = [(order_id, 200 + order_id / 1000) for order_id in range(4289, 4400)]
        with tempfile.TemporaryDirectory() as directory:
            result = failover_result(write_acks(directory, old + new), killed_at=104.49, promoted_at=104.7,
                                     relaunched_at=105.0, api_ready_at=135.0, present_ids=set(range(1, 4289)))
        self.assertEqual(result["acknowledged_old_primary"], 499)
        self.assertEqual(result["lost_acknowledged_orders"], 210)
        self.assertEqual(result["lost_order_ids_sample"][:2], [4289, 4290])
        self.assertEqual(result["reused_order_ids"], 111)
        self.assertEqual(result["acknowledged_after_kill"], 111)

    def test_rto_ignores_late_responses_of_the_old_primary(self):
        # 201s that arrive just after the kill were committed before it; RTO waits for the new API.
        acks = [(1, 10.0), (2, 10.02), (3, 10.05), (4, 43.5), (5, 44.0)]
        with tempfile.TemporaryDirectory() as directory:
            result = failover_result(write_acks(directory, acks), killed_at=10.01, promoted_at=10.3,
                                     relaunched_at=11.0, api_ready_at=43.0, present_ids={1, 2, 3})
        self.assertEqual(result["rto_seconds"], 33.49)
        self.assertEqual(result["acknowledged_before_kill"], 1)
        self.assertEqual(result["acknowledged_old_primary"], 3)
        self.assertEqual(result["lost_acknowledged_orders"], 0)
        self.assertEqual(result["reused_order_ids"], 0)


if __name__ == "__main__":
    unittest.main()
