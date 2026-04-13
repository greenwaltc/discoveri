"""Read-only database metrics and simple daily rollups (Phase 10 Part A).

Optional item from the Phase 10 plan (queue depth now vs 24h ago) is not
implemented: it would need time-series snapshots or a rollup table beyond the
current schema.
"""

from __future__ import annotations

import json
from typing import Any

import psycopg
import sqlite3

from app import db


def collect_metrics(connection: psycopg.Connection | sqlite3.Connection) -> dict[str, Any]:
    """Run aggregate queries and return a JSON-serializable report."""
    if db.is_sqlite_connection(connection):
        return _collect_sqlite(connection)
    return _collect_postgres(connection)


def _one_int(cursor: Any, sql: str, params: tuple[Any, ...] = ()) -> int:
    cursor.execute(sql, params)
    row = cursor.fetchone()
    if row is None:
        return 0
    return int(next(iter(dict(row).values())))


def _fetch_all_dicts(cursor: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    return [dict(r) for r in rows]


def _collect_sqlite(connection: sqlite3.Connection) -> dict[str, Any]:
    with db.open_cursor(connection) as cursor:
        totals = {
            "artists": _one_int(cursor, "SELECT COUNT(*) AS c FROM artists"),
            "active_edges": _one_int(
                cursor,
                "SELECT COUNT(*) AS c FROM artist_similarity_edges WHERE is_active = 1",
            ),
        }
        queue_rows = _fetch_all_dicts(
            cursor,
            """
            SELECT status AS crawl_status, COUNT(*) AS job_count
            FROM crawl_queue
            GROUP BY status
            ORDER BY status
            """,
        )
        fetch_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT date(COALESCE(finished_at, started_at)) AS day,
                   status,
                   COUNT(*) AS run_count
            FROM artist_fetch_runs
            WHERE COALESCE(finished_at, started_at) IS NOT NULL
            GROUP BY 1, 2
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        artists_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT date(created_at) AS day, COUNT(*) AS new_artists
            FROM artists
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        edges_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT date(first_seen_at) AS day, COUNT(*) AS new_edges
            FROM artist_similarity_edges
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        neighbor_avg = _fetch_all_dicts(
            cursor,
            """
            SELECT date(finished_at) AS day,
                   AVG(neighbor_count) AS avg_neighbor_count,
                   COUNT(*) AS succeeded_runs
            FROM artist_fetch_runs
            WHERE status = 'succeeded' AND finished_at IS NOT NULL
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )

    return {
        "backend": "sqlite",
        "totals": totals,
        "crawl_queue_by_status": queue_rows,
        "fetch_runs_by_day": fetch_by_day,
        "artists_created_by_day": artists_by_day,
        "edges_first_seen_by_day": edges_by_day,
        "succeeded_fetch_neighbor_avg_by_day": neighbor_avg,
        "in_process_counters": None,
    }


def _collect_postgres(connection: psycopg.Connection) -> dict[str, Any]:
    with db.open_cursor(connection) as cursor:
        totals = {
            "artists": _one_int(cursor, "SELECT COUNT(*)::bigint AS c FROM artists"),
            "active_edges": _one_int(
                cursor,
                "SELECT COUNT(*)::bigint AS c FROM artist_similarity_edges WHERE is_active = TRUE",
            ),
        }
        queue_rows = _fetch_all_dicts(
            cursor,
            """
            SELECT status AS crawl_status, COUNT(*)::bigint AS job_count
            FROM crawl_queue
            GROUP BY status
            ORDER BY status
            """,
        )
        fetch_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT (date_trunc('day', COALESCE(finished_at, started_at) AT TIME ZONE 'UTC')
                AT TIME ZONE 'UTC')::date AS day,
                status,
                COUNT(*)::bigint AS run_count
            FROM artist_fetch_runs
            WHERE COALESCE(finished_at, started_at) IS NOT NULL
            GROUP BY 1, 2
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        artists_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT (date_trunc('day', created_at AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')::date AS day,
                COUNT(*)::bigint AS new_artists
            FROM artists
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        edges_by_day = _fetch_all_dicts(
            cursor,
            """
            SELECT (date_trunc('day', first_seen_at AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')::date AS day,
                COUNT(*)::bigint AS new_edges
            FROM artist_similarity_edges
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )
        neighbor_avg = _fetch_all_dicts(
            cursor,
            """
            SELECT (date_trunc('day', finished_at AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')::date AS day,
                AVG(neighbor_count)::float AS avg_neighbor_count,
                COUNT(*)::bigint AS succeeded_runs
            FROM artist_fetch_runs
            WHERE status = 'succeeded' AND finished_at IS NOT NULL
            GROUP BY 1
            ORDER BY day DESC
            LIMIT 14
            """,
        )

    return {
        "backend": "postgres",
        "totals": totals,
        "crawl_queue_by_status": queue_rows,
        "fetch_runs_by_day": fetch_by_day,
        "artists_created_by_day": artists_by_day,
        "edges_first_seen_by_day": edges_by_day,
        "succeeded_fetch_neighbor_avg_by_day": neighbor_avg,
        "in_process_counters": None,
    }


def enrich_with_runtime_counters(report: dict[str, Any]) -> dict[str, Any]:
    """Attach :mod:`app.metrics` snapshot (copy) for one-shot inspection."""
    from app import metrics

    out = dict(report)
    out["in_process_counters"] = metrics.snapshot()
    return out


def format_text(report: dict[str, Any]) -> str:
    """Human-readable multi-section dump."""
    lines: list[str] = []
    lines.append(f"backend={report.get('backend')}")
    lines.append("")
    lines.append("--- totals ---")
    for key, val in report.get("totals", {}).items():
        lines.append(f"  {key}: {val}")
    lines.append("")
    lines.append("--- crawl_queue_by_status ---")
    for row in report.get("crawl_queue_by_status", []):
        lines.append(f"  {row}")
    lines.append("")
    lines.append("--- fetch_runs_by_day (up to 14 buckets) ---")
    for row in report.get("fetch_runs_by_day", []):
        lines.append(f"  {row}")
    lines.append("")
    lines.append("--- artists_created_by_day ---")
    for row in report.get("artists_created_by_day", []):
        lines.append(f"  {row}")
    lines.append("")
    lines.append("--- edges_first_seen_by_day ---")
    for row in report.get("edges_first_seen_by_day", []):
        lines.append(f"  {row}")
    lines.append("")
    lines.append("--- succeeded_fetch_neighbor_avg_by_day ---")
    for row in report.get("succeeded_fetch_neighbor_avg_by_day", []):
        lines.append(f"  {row}")
    lines.append("")
    lines.append("--- in_process_counters ---")
    ipc = report.get("in_process_counters")
    lines.append(f"  {ipc}")
    return "\n".join(lines) + "\n"


def format_json(report: dict[str, Any]) -> str:
    """Pretty JSON for tooling."""

    def _default(o: Any) -> Any:
        if isinstance(o, (set, frozenset)):
            return list(o)
        raise TypeError(f"Object of type {type(o)!r} is not JSON serializable")

    return json.dumps(report, indent=2, default=_default) + "\n"
