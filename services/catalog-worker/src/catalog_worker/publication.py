"""Coordinate one candidate on the caller-owned PostgreSQL session."""

import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .archives import snapshot_cache
from .catalog import Counts, batches, collect
from .reporting import event, message
from .source import Snapshot, records

PIPELINE = "2"


def import_snapshot(
    db: psycopg.Connection,
    snapshot: Snapshot,
    mode: str,
    listed: set[str] | None,
    revision: str,
    batch_size: int,
    cache_dir: Path | None = None,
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
                with snapshot_cache(
                    cache_dir,
                    snapshot.date,
                    snapshot.manifest,
                    snapshot.signature,
                    snapshot.directory is not None,
                ) as cache:
                    collect(
                        stage, lambda kind: records(snapshot, kind, scratch, cache), listed, counts
                    )
                event(
                    "loading_database",
                    generation=candidate,
                    scratch_bytes=(scratch / "catalog.sqlite").stat().st_size,
                )
                for batch in batches(stage, batch_size):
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
