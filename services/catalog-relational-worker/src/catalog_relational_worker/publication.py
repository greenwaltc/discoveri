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
PREPARATION_BATCH_SIZE = 5000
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
    *,
    compare: bool = False,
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
            if compare:
                cursor.execute("SELECT ingestion.compare_relational_batch(%s)", (candidate,))
            else:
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
    requested: int | None = None,
    inspect: bool = False,
    minimum_available_memory_mib: int = 0,
) -> None:
    db.execute("SET ROLE catalog_worker")
    result = db.execute(
        "SELECT run_id, disposition FROM ingestion.relational_entry(%s, %s, %s, %s, %s)",
        (snapshot.date, mode, revision, Jsonb(snapshot.provenance()), requested),
    ).fetchone()
    assert result is not None
    candidate, disposition = result
    context = {"generation": candidate, "snapshot": snapshot.date, "mode": mode}
    if inspect:
        event("inspection", disposition=disposition, **context)
        return
    if disposition == "published":
        event("already_published", **context)
        return

    counts = {
        group: {"input": 0, "included": 0, "emitted": 0, "rejected": 0}
        for group in projection.GROUPS
    }
    phase = "acquire"
    started = now = monotonic()
    try:
        if disposition in ("load", "reconcile"):
            event("loading", disposition=disposition, **context)
            with TemporaryDirectory(prefix="relational-", dir=scratch_dir) as work:
                root = Path(work)
                event("scratch_space", free_bytes=shutil.disk_usage(root).free, **context)
                with acquire(snapshot, root, cache) as archive, scratch.server(root) as source:
                    phase = "source_copy"
                    now = monotonic()
                    source_counts = scratch.load(source, archive, root)
                    event(
                        "source_copy_complete",
                        elapsed_seconds=round(monotonic() - now, 3),
                        **context,
                    )
                    phase = "projection"
                    now = monotonic()
                    event("projecting", **context)
                    projection.prepare(source, allowlist)
                    event(
                        "projection_ready", elapsed_seconds=round(monotonic() - now, 3), **context
                    )
                    phase = "destination_load"
                    now = last_report = monotonic()
                    db.execute("SELECT ingestion.open_copy_stage()")
                    for group, table in projection.GROUPS.items():
                        counts[group]["input"] = source_counts[table]
                        batches = sent_bytes = 0
                        selected = group if mode == "subset" else None
                        for bounds in projection.ranges(
                            source, table, SOURCE_ID_RANGE_WIDTH, selected
                        ):
                            rows, transferred = relay_batch(
                                source,
                                db,
                                candidate,
                                group,
                                bounds,
                                compare=disposition == "reconcile",
                            )
                            counts[group]["included"] += rows
                            counts[group]["emitted"] += rows
                            sent_bytes += transferred
                            batches += 1
                            progress = monotonic()
                            if progress - last_report >= PROGRESS_INTERVAL_SECONDS:
                                event("load_progress", group=group, counts=counts, **context)
                                last_report = progress
                        event(
                            "group_loaded",
                            group=group,
                            counts=counts[group],
                            batches=batches,
                            sent_bytes=sent_bytes,
                            **context,
                        )
                    event(
                        "destination_loaded", elapsed_seconds=round(monotonic() - now, 3), **context
                    )
            phase = "seal"
            db.execute("SELECT ingestion.seal_relational(%s, %s)", (candidate, Jsonb(counts)))
        phase = "search_prepare"
        now = last_report = monotonic()
        previous_phase = None
        event("preparing", **context)
        while True:
            step = db.execute(
                "SELECT ingestion.step_relational(%s, %s)", (candidate, PREPARATION_BATCH_SIZE)
            ).fetchone()
            assert step is not None
            progress = step[0]
            current_phase = progress["phase"]
            if (
                current_phase != previous_phase
                or monotonic() - last_report >= PROGRESS_INTERVAL_SECONDS
            ):
                event("preparation_progress", progress=progress, **context)
                previous_phase = current_phase
                last_report = monotonic()
            if minimum_available_memory_mib and current_phase != "ready":
                memory = Path("/proc/meminfo").read_text().splitlines()
                available = next(
                    int(line.split()[1]) for line in memory if line.startswith("MemAvailable:")
                )
                if available < minimum_available_memory_mib * 1024:
                    raise RuntimeError(
                        f"Available VM memory fell to {available // 1024} MiB. "
                        "Free memory and resume at the last committed preparation range."
                    )
            if current_phase == "ready":
                counts = progress["counts"]
                break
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
        if (
            disposition == "reconcile"
            and phase in ("destination_load", "seal")
            and isinstance(error, psycopg.Error)
            and error.sqlstate == "22000"
        ):
            event("rebuild_required", **context, **report)
            # Clear the session-local COPY stage before the replacement installs its own.
            db.execute("DISCARD TEMP")
            return publish(
                db,
                snapshot,
                mode,
                allowlist,
                revision,
                scratch_dir,
                cache,
                minimum_available_memory_mib=minimum_available_memory_mib,
            )
        if not db.closed:
            try:
                if phase in ("search_prepare", "publish"):
                    db.execute(
                        "SELECT ingestion.relational_interrupted(%s, %s)",
                        (candidate, report["error"]),
                    )
                elif disposition == "load":
                    db.execute(
                        "SELECT ingestion.fail_run(%s, %s)",
                        (candidate, Jsonb({**counts, **report})),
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
