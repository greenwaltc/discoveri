"""Coordinate one candidate on the caller-owned PostgreSQL session."""

import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from time import monotonic

import psycopg
from psycopg.types.json import Jsonb

from .archives import snapshot_cache
from .catalog import Counts, batches, collect
from .database_load import copy_batch
from .release import DEFAULT_RELEASE_WORKERS
from .reporting import PROGRESS_INTERVAL_SECONDS, event, message
from .source import InvalidRecord, Snapshot, snapshot_lines

PIPELINE = "2"


def import_snapshot(
    db: psycopg.Connection,
    snapshot: Snapshot,
    mode: str,
    listed: set[str] | None,
    revision: str,
    batch_size: int,
    cache_dir: Path | None = None,
    release_workers: int = DEFAULT_RELEASE_WORKERS,
    *,
    load_method: str = "json",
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
    context = {"generation": candidate, "snapshot": snapshot.date, "mode": mode}
    started = phase_started = monotonic()
    phase = "staging"
    event("loading", **context)
    try:
        with tempfile.TemporaryDirectory(prefix="catalog-worker-") as temp:
            scratch = Path(temp)
            event("staging", scratch_available_bytes=shutil.disk_usage(scratch).free, **context)
            with closing(sqlite3.connect(scratch / "catalog.sqlite")) as stage:
                with snapshot_cache(
                    cache_dir,
                    snapshot.date,
                    snapshot.manifest,
                    snapshot.signature,
                    snapshot.directory is not None,
                ) as cache:
                    song_files = collect(
                        stage,
                        lambda kind: snapshot_lines(snapshot, kind, scratch, cache),
                        listed,
                        counts,
                        release_workers,
                        scratch=scratch,
                    )
                phase = "loading_database"
                phase_started = last_report = monotonic()
                event(
                    phase,
                    elapsed_seconds=round(phase_started - started, 2),
                    scratch_bytes=(scratch / "catalog.sqlite").stat().st_size
                    + sum(path.stat().st_size for path in song_files),
                    batch_size=batch_size,
                    load_method=load_method,
                    counts=counts,
                    **context,
                )
                loaded = 0
                if load_method == "copy":
                    db.execute("SELECT ingestion.open_copy_stage()")
                with closing(batches(stage, batch_size, song_files)) as load_batches:
                    for loaded, batch in enumerate(load_batches, 1):
                        if load_method == "copy":
                            copy_batch(db, candidate, batch)
                        else:
                            db.execute(
                                "SELECT ingestion.load_batch(%s, %s::jsonb)", (candidate, batch)
                            )
                        now = monotonic()
                        if now - last_report >= PROGRESS_INTERVAL_SECONDS:
                            event(
                                "database_load_progress",
                                batches_loaded=loaded,
                                elapsed_seconds=round(now - phase_started, 2),
                                **context,
                            )
                            last_report = now
            event(
                "database_load_complete",
                batches_loaded=loaded,
                elapsed_seconds=round(monotonic() - phase_started, 2),
                **context,
            )
            phase = "preparing"
            phase_started = monotonic()
            event(phase, **context)
            db.execute("SELECT ingestion.prepare(%s, %s)", (candidate, Jsonb(counts)))
            event("prepared", elapsed_seconds=round(monotonic() - phase_started, 2), **context)
            phase = "publishing"
            phase_started = monotonic()
            event(phase, **context)
            db.execute("SELECT ingestion.publish(%s)", (candidate,))
    except Exception as exc:
        details: dict[str, object] = {
            "phase": phase,
            "phase_elapsed_seconds": round(monotonic() - phase_started, 2),
            "elapsed_seconds": round(monotonic() - started, 2),
            "error": message(exc),
            "error_type": type(exc).__name__,
        }
        if isinstance(exc, InvalidRecord):
            details.update(archive=exc.archive, line=exc.line, record_mbid=exc.record_mbid)
        if isinstance(exc, psycopg.Error):
            details.update(sqlstate=exc.sqlstate)
        event("import_failed", counts=counts, **context, **details)
        if not db.closed:
            try:
                db.execute(
                    "SELECT ingestion.fail_run(%s, %s)",
                    (candidate, Jsonb({**counts, **details})),
                )
            except psycopg.Error as ledger_error:
                event("failure_report_write_failed", sqlstate=ledger_error.sqlstate, **context)
        raise
    event("published", counts=counts, elapsed_seconds=round(monotonic() - started, 2), **context)
