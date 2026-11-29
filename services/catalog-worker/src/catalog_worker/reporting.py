"""Format worker outcomes for logs and failure reports."""

import json
from datetime import UTC, datetime

import psycopg

PROGRESS_INTERVAL_SECONDS = 15


def event(status: str, **fields: object) -> None:
    print(
        json.dumps({"time": datetime.now(UTC).isoformat(), "status": status, **fields}), flush=True
    )


def message(exc: Exception) -> str:
    if isinstance(exc, psycopg.Error):
        return exc.diag.message_primary or "Database connection failed"
    return str(exc)
