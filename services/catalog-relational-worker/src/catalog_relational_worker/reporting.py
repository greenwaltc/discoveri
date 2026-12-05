"""Format worker outcomes for logs and failure reports."""

import json
import os
from datetime import UTC, datetime

import psycopg
from psycopg.conninfo import conninfo_to_dict

PROGRESS_INTERVAL_SECONDS = 15


def event(status: str, **fields: object) -> None:
    severity = {
        "fatal": "ERROR",
        "maintenance_failed": "ERROR",
        "failure_report_write_failed": "WARN",
        "import_failed": "WARN",
        "rebuild_required": "WARN",
        "retry": "WARN",
    }.get(status, "INFO")
    print(json.dumps({
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "severity": severity,
        "event_name": f"catalog.{status}",
        "message": status.replace("_", " ").capitalize(),
        "resource": {
            "service.name": "catalog-relational-worker",
            "deployment.environment.name": os.environ.get("DEPLOYMENT_ENVIRONMENT") or "development",
        },
        "attributes": fields,
    }), flush=True)


def message(exc: Exception) -> str:
    if isinstance(exc, psycopg.Error):
        if isinstance(exc, psycopg.OperationalError) and not exc.sqlstate:
            return "Database connection failed"
        detail = exc.diag.message_primary or "Database operation failed"
    else:
        detail = str(exc)
    dsn = os.environ.get("RELATIONAL_DATABASE_URL")
    if dsn:
        detail = detail.replace(dsn, "[redacted]")
        try:
            password = conninfo_to_dict(dsn).get("password")
        except psycopg.Error:
            return type(exc).__name__
        if isinstance(password, str) and password:
            detail = detail.replace(password, "[redacted]")
    return detail
