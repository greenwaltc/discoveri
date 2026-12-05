"""Load and publish one private catalog candidate using its lock-owning session."""

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import TypedDict

import psycopg
from psycopg.types.json import Jsonb

from . import canonical, projection, release_context, scratch
from .projection import relay_copy
from .reporting import PROGRESS_INTERVAL_SECONDS, event, message
from .source import Snapshot, acquire
from .transfer import matches

PIPELINE = "relational-core/1"
# Change this when a new worker would emit different rows for a committed source range.
PROJECTION_VERSION = 1
SOURCE_ID_RANGE_WIDTH = 20_000
PREPARATION_BATCH_SIZE = 5000
COPY_INPUT = """
    COPY pg_temp.discoveri_catalog_input (
        group_name, mbid, display_name, subtype, aliases, artwork_release_mbid,
        artist_mbids, credited_names, join_phrases
    ) FROM STDIN
"""


class SourceGroup(TypedDict):
    group_name: str
    first_id: int | None
    last_id: int | None
    input_count: int


def load_release_artwork(
    source: psycopg.Connection, destination: psycopg.Connection, candidate: int
) -> None:
    with destination.transaction(), destination.cursor() as cursor, source.cursor() as reader:
        cursor.execute("SELECT ingestion.open_release_artwork_stage()")
        with (
            reader.copy(projection.ARTWORK_EXPORT) as exported,
            cursor.copy(
                "COPY pg_temp.discoveri_release_artwork_input "
                "(release_mbid, release_group_mbid) FROM STDIN"
            ) as staged,
        ):
            relay_copy(exported, staged)
        cursor.execute("SELECT ingestion.merge_release_artwork(%s)", (candidate,))


def relay_batch(
    source: psycopg.Connection,
    destination: psycopg.Connection,
    candidate: int,
    group: str,
    bounds: tuple[int, int],
    *,
    compare: bool = False,
    receipt: bool = False,
) -> tuple[int, int]:
    # The temporary destination stage is cleared on commit, including empty ranges.
    with destination.transaction(), destination.cursor() as cursor, source.cursor() as reader:
        with (
            reader.copy(projection.export_query(group), bounds) as exported,
            cursor.copy(COPY_INPUT) as staged,
        ):
            transferred = relay_copy(exported, staged)
        rows = cursor.rowcount
        if receipt:
            committed = cursor.execute(
                "SELECT ingestion.merge_relational_range(%s, %s, %s, %s)",
                (candidate, group, *bounds),
            ).fetchone()
            if committed != (rows,):
                raise RuntimeError("COPY row count differs from its database receipt")
        elif rows:
            if compare:
                cursor.execute("SELECT ingestion.compare_relational_batch(%s)", (candidate,))
            else:
                cursor.execute("SELECT ingestion.merge_copy_batch(%s)", (candidate,))
    return rows, transferred


def load_plan(
    db: psycopg.Connection,
    candidate: int,
    source_groups: list[SourceGroup] | None = None,
) -> dict | None:
    row = db.execute(
        "SELECT ingestion.plan_relational_load(%s, %s, %s, %s)",
        (
            candidate,
            PROJECTION_VERSION,
            SOURCE_ID_RANGE_WIDTH,
            Jsonb(source_groups) if source_groups is not None else None,
        ),
    ).fetchone()
    assert row is not None
    return row[0]


def finish_load(db: psycopg.Connection, candidate: int) -> bool:
    return db.execute("SELECT ingestion.finish_relational_load(%s)", (candidate,)).fetchone() == (
        True,
    )


def adopt_legacy_load(
    db: psycopg.Connection,
    candidate: int,
    counts: dict[str, dict[str, int]],
    archive_digest: str,
    context: dict[str, int | str],
) -> None:
    def log_progress(notice: psycopg.errors.Diagnostic) -> None:
        message = notice.message_primary or ""
        prefix = "discoveri_adoption_progress "
        if message.startswith(prefix):
            progress = json.loads(message.removeprefix(prefix))
            if progress.get("expected"):
                progress["percent"] = round(100 * progress["checked"] / progress["expected"], 2)
            event("adoption_progress", **context, **progress)

    db.add_notice_handler(log_progress)
    try:
        db.execute(
            "SELECT ingestion.adopt_relational_load(%s, %s, %s)",
            (candidate, Jsonb(counts), archive_digest),
        )
    finally:
        db.remove_notice_handler(log_progress)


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
    adopt_counts: list[int] | None = None,
    minimum_available_memory_mib: int = 0,
    redirects: tuple[Path, str] | None = None,
) -> None:
    if redirects is not None and not matches(*redirects):
        raise ValueError("Canonical archive SHA-256 mismatch")
    db.execute("SET ROLE catalog_worker")
    result = db.execute(
        "SELECT run_id, disposition FROM ingestion.relational_entry(%s, %s, %s, %s, %s)",
        (snapshot.date, mode, revision, Jsonb(snapshot.provenance()), requested),
    ).fetchone()
    assert result is not None
    candidate, disposition = result
    context: dict[str, int | str] = {
        "generation": candidate,
        "snapshot": snapshot.date,
        "mode": mode,
    }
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
    tracked = disposition == "resume_load"
    started = now = monotonic()
    try:
        context_phase = release_context.open_build(db, candidate, snapshot, mode, revision, backfill=False)
        if adopt_counts is not None and disposition == "resume_load":
            raise ValueError("Use recovery without adoption counts for a checkpointed load")
        if disposition == "resume_load":
            checkpoint = load_plan(db, candidate)
            assert checkpoint is not None
            if all(group["next_id"] is None for group in checkpoint.values()):
                phase = "seal"
                if not finish_load(db, candidate):
                    raise RuntimeError("The committed load plan is incomplete")
                event("load_sealed_from_receipts", **context)
                disposition = "resume"

        if adopt_counts is not None and disposition == "reconcile":
            phase = "legacy_adoption"
            counts = {
                group: {"included": count, "emitted": count, "rejected": 0}
                for group, count in zip(projection.GROUPS, adopt_counts, strict=True)
            }
            event("adoption_validating", expected_counts=counts, **context)
            adopt_legacy_load(db, candidate, counts, snapshot.digest, context)
            event("adoption_sealed", **context)
        elif disposition in ("load", "reconcile", "resume_load"):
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
                    projection.prepare(source, allowlist, redirects[0] if redirects else None)
                    event(
                        "projection_ready", elapsed_seconds=round(monotonic() - now, 3), **context
                    )
                    phase = "destination_load"
                    now = last_report = monotonic()
                    source_groups: list[SourceGroup] = []
                    for group, table in projection.GROUPS.items():
                        first, last = projection.bounds(
                            source, table, group if mode == "subset" else None
                        )
                        source_groups.append(
                            {
                                "group_name": group,
                                "first_id": first,
                                "last_id": last,
                                "input_count": source_counts[table],
                            }
                        )
                    compare = disposition == "reconcile"
                    # Preserve the run if the plan commits but its acknowledgement is lost.
                    tracked = not compare
                    saved = load_plan(db, candidate, source_groups) if tracked else None
                    load_release_artwork(source, db, candidate)
                    db.execute("SELECT ingestion.open_copy_stage()")
                    for group_plan in source_groups:
                        group = group_plan["group_name"]
                        checkpoint = saved[group] if saved is not None else None
                        first = group_plan["first_id"]
                        last = group_plan["last_id"]
                        counts[group]["input"] = group_plan["input_count"]
                        if checkpoint is not None:
                            first = checkpoint["next_id"]
                            counts[group]["included"] = counts[group]["emitted"] = checkpoint[
                                "emitted"
                            ]
                        batches = sent_bytes = 0
                        if first is not None and last is not None:
                            stop = int(last)
                            for start in range(int(first), stop + 1, SOURCE_ID_RANGE_WIDTH):
                                rows, transferred = relay_batch(
                                    source,
                                    db,
                                    candidate,
                                    group,
                                    (start, min(start + SOURCE_ID_RANGE_WIDTH - 1, stop)),
                                    compare=compare,
                                    receipt=tracked,
                                )
                                counts[group]["included"] += rows
                                counts[group]["emitted"] += rows
                                sent_bytes += transferred
                                batches += 1
                                progress = monotonic()
                                if progress - last_report >= PROGRESS_INTERVAL_SECONDS:
                                    event(
                                        "load_progress",
                                        group=group,
                                        counts=counts,
                                        disposition=disposition,
                                        **context,
                                    )
                                    last_report = progress
                        event(
                            "group_loaded",
                            group=group,
                            counts=counts[group],
                            batches=batches,
                            sent_bytes=sent_bytes,
                            disposition=disposition,
                            **context,
                        )
                    event(
                        "destination_loaded", elapsed_seconds=round(monotonic() - now, 3), **context
                    )
                    if context_phase == "official":
                        phase = "release_context"
                        release_context.load_official(source, db, candidate)
                        context_phase = "versions"
            phase = "seal"
            if compare:
                db.execute("SELECT ingestion.seal_relational(%s, %s)", (candidate, Jsonb(counts)))
            elif not finish_load(db, candidate):
                raise RuntimeError("The committed load plan is incomplete")
        phase = "release_context"
        if context_phase == "official":
            release_context.load_from_snapshot(
                db, candidate, snapshot, allowlist, scratch_dir, cache,
                redirects[0] if redirects else None,
            )
        release_context.prepare(db, candidate, minimum_available_memory_mib)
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
        validated_revision = None
        if redirects is not None:
            archive, digest = redirects
            audited = canonical.stage(db, candidate, snapshot.digest, digest, archive)
            event("canonical_audited", revision=audited["id"], audit=audited["audit"], **context)
            if not audited["valid"]:
                raise ValueError("Canonical redirect audit failed for the prepared generation")
            validated_revision = audited["id"]
        with db.transaction():
            if validated_revision is not None:
                db.execute(
                    "SELECT ingestion.select_canonical(%s,NULL,%s)", (candidate, validated_revision)
                )
            db.execute("SELECT ingestion.publish_release_context(%s)", (candidate,))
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
                redirects=redirects,
            )
        if not db.closed:
            try:
                if phase in ("release_context", "search_prepare", "publish"):
                    db.execute(
                        "SELECT ingestion.relational_interrupted(%s, %s)",
                        (candidate, report["error"]),
                    )
                elif (disposition == "load" and not tracked) or (
                    phase == "seal" and tracked and isinstance(error, psycopg.DataError)
                ):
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
