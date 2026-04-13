from __future__ import annotations

import unittest

from app import metrics


class MetricsTestCase(unittest.TestCase):
    def tearDown(self) -> None:
        metrics.reset()

    def test_snapshot_reflects_counters(self) -> None:
        metrics.reset()
        metrics.record_fetch_attempt()
        metrics.record_fetch_success(latency_seconds=0.5)
        metrics.record_reconcile()
        snap = metrics.snapshot()
        self.assertEqual(snap["fetch_attempts"], 1)
        self.assertEqual(snap["fetch_successes"], 1)
        self.assertEqual(snap["reconciles"], 1)
        self.assertEqual(snap["fetch_latency_avg_seconds"], 0.5)
