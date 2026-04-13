"""In-process runtime metrics for the crawler (Phase 10 Part A).

These counters reset on process restart. For persisted KPIs and daily rollups,
use ``scripts/inspect_metrics.py`` (SQL against the database).

TODO(Phase 10 follow-up): optional periodic INFO log line every 1 minute
summarizing counter snapshots (e.g. background timer or wall-clock guard in the
worker idle loop). Not implemented in the initial Part A merge.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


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


def reset() -> None:
    """Reset all in-process counters (intended for tests)."""
    global _state
    with _lock:
        _state = _Counters()


def snapshot() -> dict[str, float | int]:
    """Return a shallow copy of counters for logging or debugging."""
    with _lock:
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
