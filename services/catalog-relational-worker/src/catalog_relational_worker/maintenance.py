"""Expire inactive generations and report the freshness of the visible import."""

import os
from datetime import UTC, datetime

import psycopg

from .reporting import event, message


def main() -> int:
    try:
        with psycopg.connect(os.environ["RELATIONAL_DATABASE_URL"], connect_timeout=10) as db:
            db.execute("SET ROLE catalog_maintenance")
            expired = db.execute("SELECT * FROM ingestion.expire()").fetchall()
            active = db.execute(
                "SELECT snapshot, published_at FROM ingestion.active_import()"
            ).fetchone()
        event(
            "maintenance_completed",
            expired=len(expired),
            active_snapshot=active[0] if active else None,
            publication_age_seconds=int((datetime.now(UTC) - active[1]).total_seconds())
            if active
            else None,
        )
        return 0
    except (psycopg.Error, KeyError) as exc:
        event("maintenance_failed", error_type=type(exc).__name__, error=message(exc))
        return 1
