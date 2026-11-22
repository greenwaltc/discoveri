"""Import one pinned snapshot using a single direct PostgreSQL session."""

import argparse
import json
import lzma
import os
import sqlite3
import sys
import tarfile
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError

import psycopg
import yaml
from psycopg.types.json import Jsonb

from .catalog import Counts, allowlist, batches, collect
from .source import Snapshot, resolve

PIPELINE = "1"


def event(status: str, **fields: object) -> None:
    print(
        json.dumps({"time": datetime.now(UTC).isoformat(), "status": status, **fields}), flush=True
    )


def message(exc: Exception) -> str:
    if isinstance(exc, psycopg.Error):
        return exc.diag.message_primary or "Database connection failed"
    return str(exc)


def import_snapshot(
    db: psycopg.Connection, snapshot: Snapshot, mode: str, listed: set[str] | None, revision: str
) -> None:
    """Publish or report a replay on a caller-owned autocommit session that holds the import lock."""
    db.execute("SET ROLE catalog_worker")
    run = db.execute(
        "SELECT run_id, replay FROM ingestion.begin_run(%s, %s, %s, %s, %s)",
        (snapshot.date, mode, revision, PIPELINE, Jsonb(snapshot.files)),
    ).fetchone()
    assert run is not None
    candidate, replay = run
    if replay:
        event("already_published", generation=candidate)
        return

    counts: Counts = {
        group: {"input": 0, "included": 0, "emitted": 0, "rejected": 0}
        for group in ("artists", "albums", "songs")
    }
    event("loading", generation=candidate, snapshot=snapshot.date, mode=mode)
    try:
        with tempfile.TemporaryDirectory(prefix="catalog-worker-") as temp:
            scratch = Path(temp)
            with closing(sqlite3.connect(scratch / "catalog.sqlite")) as stage:
                collect(stage, snapshot, scratch, listed, counts)
                for batch in batches(stage):
                    db.execute("SELECT ingestion.load_batch(%s, %s::jsonb)", (candidate, batch))
            db.execute("SELECT ingestion.prepare(%s, %s)", (candidate, Jsonb(counts)))
            db.execute("SELECT ingestion.publish(%s)", (candidate,))
    except Exception as exc:
        if not db.closed:
            db.execute(
                "SELECT ingestion.fail_run(%s, %s)",
                (candidate, Jsonb({**counts, "error": message(exc)})),
            )
        raise
    event("published", generation=candidate, counts=counts)


def transient(exc: Exception) -> bool:
    if isinstance(exc, HTTPError):
        return exc.code == 429 or 500 <= exc.code < 600
    if isinstance(exc, psycopg.OperationalError):
        return not exc.sqlstate or exc.sqlstate.startswith("08")
    return isinstance(exc, (TimeoutError, ConnectionError, IncompleteRead, URLError))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot", help="remote YYYYMMDD-HHMMSS (default: upstream LATEST)")
    source.add_argument(
        "--directory", type=Path, help="local dated directory with SHA256SUMS and archives"
    )
    parser.add_argument("--mode", required=True, choices=["subset", "full"])
    parser.add_argument("--allowlist", type=Path)
    args = parser.parse_args()

    snapshot = None
    try:
        listed, revision = allowlist(args.mode, args.allowlist)
        dsn = os.environ.get("CATALOG_DATABASE_URL")
        if not dsn:
            raise ValueError("Set CATALOG_DATABASE_URL to a direct or session connection")
        for attempt in range(1, 4):
            try:
                # LATEST can advance between attempts. Reconnect using the manifest already pinned.
                if snapshot is None:
                    snapshot = resolve(args.snapshot, args.directory)
                with psycopg.connect(
                    dsn, autocommit=True, connect_timeout=10, application_name="catalog-worker"
                ) as db:
                    import_snapshot(db, snapshot, args.mode, listed, revision)
                return 0
            except (OSError, IncompleteRead, psycopg.OperationalError) as exc:
                if attempt == 3 or not transient(exc):
                    raise
                event("retry", attempt=attempt, reason=message(exc))
                time.sleep(2 ** (attempt - 1))
    except (
        ValueError,
        TypeError,
        OSError,
        EOFError,
        IncompleteRead,
        tarfile.TarError,
        lzma.LZMAError,
        psycopg.Error,
        sqlite3.Error,
        yaml.YAMLError,
    ) as exc:
        print(message(exc), file=sys.stderr)
    return 1
