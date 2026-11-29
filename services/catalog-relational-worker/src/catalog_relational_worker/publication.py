"""Load and publish one private catalog candidate using its lock-owning session."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import psycopg
from psycopg.types.json import Jsonb

from . import projection, scratch
from .reporting import PROGRESS_INTERVAL_SECONDS, event, message
from .source import Snapshot, acquire

PIPELINE = "relational-core/1"
SOURCE_ID_RANGE_WIDTH = 20_000
RELAY_BUFFER_BYTES = 64 * 1024
COPY_INPUT = """
    COPY pg_temp.discoveri_catalog_input (
        group_name, mbid, display_name, subtype, aliases, artwork_release_mbid,
        artist_mbids, credited_names, join_phrases
    ) FROM STDIN
"""


def relay_batch(
    source: psycopg.Connection,
    destination: psycopg.Connection,
    candidate: int,
    group: str,
    bounds: tuple[int, int],
) -> tuple[int, int]:
    # The temporary destination stage is cleared on commit, including empty ranges.
    with destination.transaction(), destination.cursor() as cursor, source.cursor() as reader:
        pending = bytearray()
        transferred = 0
        with (
            reader.copy(projection.export_query(group), bounds) as exported,
            cursor.copy(COPY_INPUT) as staged,
        ):
            for block in exported:
                pending.extend(block)
                if len(pending) >= RELAY_BUFFER_BYTES:
                    staged.write(pending)
                    transferred += len(pending)
                    pending.clear()
            if pending:
                staged.write(pending)
                transferred += len(pending)
        rows = cursor.rowcount
        if rows:
            cursor.execute("SELECT ingestion.merge_copy_batch(%s)", (candidate,))
    return rows, transferred


def publish(
    db: psycopg.Connection,
    snapshot: Snapshot,
    mode: str,
    allowlist: list[str],
    revision: str,
    scratch_dir: Path,
    cache: Path | None,
) -> None:
    db.execute("SET ROLE catalog_worker")
    result = db.execute(
        "SELECT run_id, replay FROM ingestion.begin_run(%s, %s, %s, %s, %s)",
        (snapshot.date, mode, revision, PIPELINE, Jsonb(snapshot.provenance())),
    ).fetchone()
    assert result is not None
    candidate, replay = result
    context = {"generation": candidate, "snapshot": snapshot.date, "mode": mode}
    if replay:
        event("already_published", **context)
        return

    counts = {
        group: {"input": 0, "included": 0, "emitted": 0, "rejected": 0}
        for group in projection.GROUPS
    }
    phase = "acquire"
    started = now = monotonic()
    try:
        event("loading", **context)
        with TemporaryDirectory(prefix="relational-", dir=scratch_dir) as work:
            root = Path(work)
            event("scratch_space", free_bytes=shutil.disk_usage(root).free, **context)
            with acquire(snapshot, root, cache) as archive, scratch.server(root) as source:
                phase = "source_copy"
                now = monotonic()
                source_counts = scratch.load(source, archive, root)
                event(
                    "source_copy_complete", elapsed_seconds=round(monotonic() - now, 3), **context
                )
                phase = "projection"
                now = monotonic()
                projection.prepare(source, allowlist)
                event("projection_ready", elapsed_seconds=round(monotonic() - now, 3), **context)
                phase = "destination_load"
                now = last_report = monotonic()
                db.execute("SELECT ingestion.open_copy_stage()")
                for group, table in projection.GROUPS.items():
                    counts[group]["input"] = source_counts[table]
                    batches = sent_bytes = 0
                    selected = group if mode == "subset" else None
                    for bounds in projection.ranges(source, table, SOURCE_ID_RANGE_WIDTH, selected):
                        rows, transferred = relay_batch(source, db, candidate, group, bounds)
                        counts[group]["included"] += rows
                        counts[group]["emitted"] += rows
                        sent_bytes += transferred
                        batches += 1
                        progress = monotonic()
                        if progress - last_report >= PROGRESS_INTERVAL_SECONDS:
                            event("load_progress", group=group, counts=counts, **context)
                            last_report = progress
                    event(
                        "group_loaded", group=group, counts=counts[group], batches=batches,
                        sent_bytes=sent_bytes, **context
                    )
                event("destination_loaded", elapsed_seconds=round(monotonic() - now, 3), **context)
        phase = "search_prepare"
        now = monotonic()
        event("preparing", **context)
        db.execute("SELECT ingestion.prepare(%s, %s)", (candidate, Jsonb(counts)))
        event("prepared", elapsed_seconds=round(monotonic() - now, 3), **context)
        phase = "publish"
        now = monotonic()
        db.execute("SELECT ingestion.publish(%s)", (candidate,))
    except Exception as error:
        report = {
            "phase": phase,
            "error": message(error),
            "error_type": type(error).__name__,
            "sqlstate": error.sqlstate if isinstance(error, psycopg.Error) else None,
            "phase_elapsed_seconds": round(monotonic() - now, 3),
        }
        event("import_failed", counts=counts, **context, **report)
        if not db.closed:
            try:
                db.execute(
                    "SELECT ingestion.fail_run(%s, %s)", (candidate, Jsonb({**counts, **report}))
                )
            except psycopg.Error as ledger_error:
                event("failure_report_write_failed", sqlstate=ledger_error.sqlstate, **context)
        raise
    event(
        "published",
        counts=counts,
        publish_seconds=round(monotonic() - now, 3),
        elapsed_seconds=round(monotonic() - started, 3),
        **context,
    )
