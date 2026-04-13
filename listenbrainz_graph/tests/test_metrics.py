from __future__ import annotations

import json
import logging
import unittest
from unittest.mock import MagicMock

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

    def test_periodic_snapshot_arms_then_logs_after_interval(self) -> None:
        metrics.reset()
        log = MagicMock(spec=logging.Logger)
        metrics.maybe_log_periodic_counter_snapshot(log, now_mono=0.0)
        log.info.assert_not_called()
        metrics.maybe_log_periodic_counter_snapshot(log, now_mono=30.0)
        log.info.assert_not_called()
        metrics.record_job_completed()
        metrics.maybe_log_periodic_counter_snapshot(log, now_mono=61.0)
        log.info.assert_called_once()
        fmt, payload = log.info.call_args[0]
        self.assertEqual(fmt, "metrics_counter_snapshot %s")
        data = json.loads(payload)
        self.assertEqual(data["job_completed"], 1)

    def test_periodic_snapshot_respects_custom_interval(self) -> None:
        metrics.reset()
        log = MagicMock(spec=logging.Logger)
        metrics.maybe_log_periodic_counter_snapshot(
            log, interval_seconds=10.0, now_mono=100.0
        )
        metrics.maybe_log_periodic_counter_snapshot(
            log, interval_seconds=10.0, now_mono=109.0
        )
        log.info.assert_not_called()
        metrics.maybe_log_periodic_counter_snapshot(
            log, interval_seconds=10.0, now_mono=110.0
        )
        log.info.assert_called_once()
