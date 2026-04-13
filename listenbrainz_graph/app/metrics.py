"""In-process runtime metrics for the crawler (Phase 10 Part A).

These counters reset on process restart. For persisted KPIs and daily rollups,
use ``scripts/inspect_metrics.py`` (SQL against the database).

The worker calls :func:`maybe_log_periodic_counter_snapshot` each loop iteration
so an INFO line with cumulative counters is emitted at most once per minute
(monotonic clock).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass

DEFAULT_SNAPSHOT_INTERVAL_SECONDS = 60.0


@dataclass
class _Counters:
    fetch_attempts: int = 0
    fetch_successes: int = 0
    fetch_failures: int = 0
    fetch_latency_sum_seconds: float = 0.0
    fetch_latency_count: int = 0
    job_completed: int = 0
    job_failed: int = 0
    idle_iterations: int = 0
    reconciles: int = 0


_lock = threading.Lock()
_state = _Counters()
_periodic_snapshot_last_mono: float | None = None


def _build_snapshot_dict_locked() -> dict[str, float | int]:
    """Build snapshot dict; caller must hold ``_lock``."""
    s = _state
    avg = 0.0
    if s.fetch_latency_count > 0:
        avg = s.fetch_latency_sum_seconds / s.fetch_latency_count
    return {
        "fetch_attempts": s.fetch_attempts,
        "fetch_successes": s.fetch_successes,
        "fetch_failures": s.fetch_failures,
        "fetch_latency_avg_seconds": round(avg, 6),
        "job_completed": s.job_completed,
        "job_failed": s.job_failed,
        "idle_iterations": s.idle_iterations,
        "reconciles": s.reconciles,
    }


def reset() -> None:
    """Reset all in-process counters and the periodic snapshot timer (tests)."""
    global _state, _periodic_snapshot_last_mono
    with _lock:
        _state = _Counters()
        _periodic_snapshot_last_mono = None


def snapshot() -> dict[str, float | int]:
    """Return a shallow copy of counters for logging or debugging."""
    with _lock:
        return _build_snapshot_dict_locked()


def maybe_log_periodic_counter_snapshot(
    logger: logging.Logger,
    *,
    interval_seconds: float = DEFAULT_SNAPSHOT_INTERVAL_SECONDS,
    now_mono: float | None = None,
) -> None:
    """If ``interval_seconds`` have passed since the last snapshot, log counters at INFO.

    The first call arms the timer without logging so the first line appears one
    full interval after the worker loop starts.

    ``now_mono`` is for tests (inject :func:`time.monotonic` values); production
    should leave it ``None``.
    """
    now = time.monotonic() if now_mono is None else now_mono
    snap: dict[str, float | int] | None = None
    with _lock:
        global _periodic_snapshot_last_mono
        if _periodic_snapshot_last_mono is None:
            _periodic_snapshot_last_mono = now
            return
        if now - _periodic_snapshot_last_mono < interval_seconds:
            return
        _periodic_snapshot_last_mono = now
        snap = _build_snapshot_dict_locked()
    logger.info("metrics_counter_snapshot %s", json.dumps(snap, sort_keys=True))


def record_fetch_attempt() -> None:
    with _lock:
        _state.fetch_attempts += 1


def record_fetch_success(*, latency_seconds: float) -> None:
    with _lock:
        _state.fetch_successes += 1
        _state.fetch_latency_sum_seconds += latency_seconds
        _state.fetch_latency_count += 1


def record_fetch_failure() -> None:
    with _lock:
        _state.fetch_failures += 1


def record_job_completed() -> None:
    with _lock:
        _state.job_completed += 1


def record_job_failed() -> None:
    with _lock:
        _state.job_failed += 1


def record_idle_iteration() -> None:
    with _lock:
        _state.idle_iterations += 1


def record_reconcile() -> None:
    with _lock:
        _state.reconciles += 1


def monotonic_seconds() -> float:
    """Wall-free timer for latency (delegates to :func:`time.monotonic`)."""
    return time.monotonic()
