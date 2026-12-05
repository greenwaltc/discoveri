"""Prepare release facts in durable ranges from a verified MusicBrainz snapshot."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from . import projection, scratch
from .reporting import PROGRESS_INTERVAL_SECONDS, event
from .source import Snapshot, acquire

OFFICIAL_TABLES = frozenset({
    "artist", "artist_credit_name", "artist_gid_redirect", "recording", "release_group",
    "release_group_primary_type", "release_status", "release", "medium", "track",
})
RANGE_WIDTH = 20_000
OFFICIAL_PROJECTION = Path(__file__).with_name("release_context.sql").read_text()


def open_build(
    db: psycopg.Connection, target: int, snapshot: Snapshot, mode: str, scope: str, *, backfill: bool
) -> str:
    row = db.execute(
        "SELECT ingestion.open_release_context(%s, %s, %s, %s, %s, %s)",
        (target, snapshot.date, mode, scope, snapshot.digest, backfill),
    ).fetchone()
    assert row is not None
    return str(row[0])


def load_official(source: psycopg.Connection, db: psycopg.Connection, target: int) -> None:
    event("official_projecting", generation=target)
    source.execute(OFFICIAL_PROJECTION)
    groups = []
    for group in ("albums", "songs"):
        relation = sql.Identifier("pg_temp", f"official_{group}")
        bounds = source.execute(
            sql.SQL("SELECT min(source_id), max(source_id), count(*) FROM {}").format(relation)
        ).fetchone()
        assert bounds is not None
        groups.append(
            {"group_name": group, "first_id": bounds[0], "last_id": bounds[1], "expected": bounds[2]}
        )
    row = db.execute("SELECT ingestion.plan_release_context(%s, %s)", (target, Jsonb(groups))).fetchone()
    assert row is not None
    last_report = monotonic()
    for group, progress in row[0].items():
        relation = sql.Identifier("pg_temp", f"official_{group}")
        if progress["next_id"] is not None:
            stop = progress["last_id"]
            for start in range(progress["next_id"], stop + 1, RANGE_WIDTH):
                end = min(start + RANGE_WIDTH - 1, stop)
                load_range(source, db, target, group, relation, start, end)
                if monotonic() - last_report >= PROGRESS_INTERVAL_SECONDS:
                    event("official_progress", generation=target, group=group, committed_through=end)
                    last_report = monotonic()
    step(db, target, RANGE_WIDTH)
    event("official_loaded", generation=target, groups=groups)


def load_range(
    source: psycopg.Connection, db: psycopg.Connection, target: int, group: str,
    relation: sql.Identifier, start: int, end: int,
) -> None:
    selected = sql.SQL("FROM {} WHERE source_id BETWEEN %s AND %s").format(relation)
    expected = source.execute(
        sql.SQL("SELECT count(*), md5(coalesce(string_agg(mbid::text, chr(10) ORDER BY mbid), '')) ")
        + selected, (start, end),
    ).fetchone()
    assert expected is not None
    with db.transaction(), db.cursor() as writer, source.cursor() as reader:
        writer.execute("SELECT ingestion.open_release_context_stage()")
        with (
            reader.copy(sql.SQL("COPY (SELECT mbid ") + selected + sql.SQL(") TO STDOUT"), (start, end)) as exported,
            writer.copy("COPY pg_temp.discoveri_official_input (mbid) FROM STDIN") as staged,
        ):
            projection.relay_copy(exported, staged)
        row = writer.execute(
            "SELECT ingestion.merge_release_context(%s, %s, %s, %s, %s)",
            (target, group, start, end, expected[1]),
        ).fetchone()
        if row != (expected[0],):
            raise RuntimeError("Official release receipt count differs from the verified source range")


def load_from_snapshot(
    db: psycopg.Connection, target: int, snapshot: Snapshot, artists: list[str],
    scratch_dir: Path, cache: Path | None, redirects: Path | None = None,
) -> None:
    with TemporaryDirectory(prefix="release-context-", dir=scratch_dir) as work:
        root = Path(work)
        event("official_scratch_space", generation=target, free_bytes=shutil.disk_usage(root).free)
        with acquire(snapshot, root, cache) as archive, scratch.server(root) as source:
            scratch.load(source, archive, root, required_tables=OFFICIAL_TABLES)
            projection.prepare_scope(source, artists)
            if redirects is not None and artists:
                projection.add_scope_targets(source, redirects)
            load_official(source, db, target)


def step(db: psycopg.Connection, target: int, batch_size: int) -> dict[str, Any]:
    row = db.execute("SELECT ingestion.step_release_context(%s, %s)", (target, batch_size)).fetchone()
    assert row is not None
    return dict(row[0])


def prepare(db: psycopg.Connection, target: int, minimum_available_memory_mib: int) -> None:
    previous_phase = ""
    last_report = 0.0
    while True:
        progress = step(db, target, 5000)
        phase = progress["phase"]
        if phase != previous_phase or monotonic() - last_report >= PROGRESS_INTERVAL_SECONDS:
            event("release_context_progress", generation=target, progress=progress)
            last_report = monotonic()
            previous_phase = phase
        if phase == "ready":
            return
        if minimum_available_memory_mib:
            memory = Path("/proc/meminfo").read_text().splitlines()
            available = next(int(line.split()[1]) for line in memory if line.startswith("MemAvailable:"))
            if available < minimum_available_memory_mib * 1024:
                raise RuntimeError("Memory reserve reached. Resume release context from its committed range.")


def backfill_active(
    db: psycopg.Connection, target: int, snapshot: Snapshot, mode: str, artists: list[str], scope: str,
    scratch_dir: Path, cache: Path | None, minimum_available_memory_mib: int,
) -> None:
    db.execute("SET ROLE catalog_worker")
    if open_build(db, target, snapshot, mode, scope, backfill=True) == "official":
        load_from_snapshot(db, target, snapshot, artists, scratch_dir, cache)
    prepare(db, target, minimum_available_memory_mib)
    event("release_context_staged", generation=target, snapshot=snapshot.date)
    row = db.execute("SELECT ingestion.activate_release_context_backfill(%s)", (target,)).fetchone()
    assert row is not None
    event(
        "release_context_activated", generation=target, snapshot=snapshot.date,
        publication_revision=row[0], ranking_revision=1,
    )
