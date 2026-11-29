"""Select searchable entities, keeping the MBID lookup and duplicate set on disk."""

import hashlib
import sqlite3
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from itertools import batched
from pathlib import Path
from time import monotonic

import yaml

from .archives import ENTITIES
from .normalization import GROUP, mbid, normalize
from .release import DEFAULT_RELEASE_WORKERS, release_records
from .reporting import PROGRESS_INTERVAL_SECONDS, event
from .source import InvalidRecord, SourceLine

type Counts = dict[str, dict[str, int]]


def allowlist(mode: str, path: Path | None) -> tuple[set[str] | None, str]:
    """Return the selected MBIDs and a replay digest independent of their order in YAML."""
    if mode == "full" and path is None:
        return None, ""
    if mode != "subset" or path is None:
        raise ValueError("Subset mode requires --allowlist; full mode takes none")
    values = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(values, list) or not values:
        raise ValueError("Expected a nonempty YAML list of artist MBIDs")
    ids = {mbid(value) for value in values}
    revision = hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()
    return ids, revision


def collect(
    stage: sqlite3.Connection,
    read_lines: Callable[[str], Generator[SourceLine]],
    listed: set[str] | None,
    counts: Counts,
    release_workers: int = DEFAULT_RELEASE_WORKERS,
) -> None:
    stage.executescript("""
        CREATE TABLE entity (kind TEXT, mbid TEXT, data TEXT, PRIMARY KEY(kind, mbid)) WITHOUT ROWID;
        CREATE TABLE artwork (recording TEXT PRIMARY KEY, unofficial INTEGER, date_key TEXT,
                              release TEXT) WITHOUT ROWID;
        CREATE TABLE needed (mbid TEXT PRIMARY KEY) WITHOUT ROWID;
    """)
    stage.executemany("INSERT INTO needed VALUES (?)", ((i,) for i in listed or ()))

    def artist_needed(entity_id: str) -> bool:
        return (
            stage.execute("SELECT 1 FROM needed WHERE mbid = ?", (entity_id,)).fetchone()
            is not None
        )

    for kind in ENTITIES:
        group = GROUP[kind]
        tally = counts[group]
        number = 0
        started = last_report = monotonic()
        archive = f"{kind}.tar.xz"
        event("archive_started", archive=archive)
        with closing(read_lines(kind)) as lines:
            normalized = (
                release_records(lines, listed, release_workers)
                if kind == "release"
                else (
                    normalize(kind, line, listed, artist_needed if listed is not None else None)
                    for line in lines
                )
            )
            with closing(normalized):
                for record in normalized:
                    number = record.line
                    tally["input"] += record.input_count
                    tally["included"] += len(record.entities)
                    for entity in record.entities:
                        if record.artwork is not None:
                            stage.execute(
                                """INSERT INTO artwork VALUES (?, ?, ?, ?)
                                   ON CONFLICT(recording) DO UPDATE SET unofficial=excluded.unofficial,
                                       date_key=excluded.date_key, release=excluded.release
                                   WHERE (excluded.unofficial, excluded.date_key, excluded.release)
                                       < (artwork.unofficial, artwork.date_key, artwork.release)""",
                                (entity.mbid, *record.artwork),
                            )
                        inserted = stage.execute(
                            "INSERT OR IGNORE INTO entity VALUES (?, ?, ?)",
                            (group, entity.mbid, entity.data),
                        )
                        if inserted.rowcount:
                            tally["emitted"] += 1
                            if entity.credited_artists:
                                stage.executemany(
                                    "INSERT OR IGNORE INTO needed VALUES (?)",
                                    ((mbid,) for mbid in entity.credited_artists),
                                )
                    if record.failure is not None:
                        tally["rejected"] += 1
                        raise InvalidRecord(kind, number, *record.failure)
                    now = monotonic()
                    if now - last_report >= PROGRESS_INTERVAL_SECONDS:
                        event(
                            "archive_progress",
                            archive=archive,
                            records_processed=number,
                            elapsed_seconds=round(now - started, 2),
                            group=group,
                            counts=tally,
                        )
                        last_report = now
        stage.commit()
        event(
            "archive_complete",
            archive=archive,
            records_processed=number,
            elapsed_seconds=round(monotonic() - started, 2),
            group=group,
            counts=tally,
        )
    missing = stage.execute("""
        SELECT mbid FROM needed EXCEPT SELECT mbid FROM entity WHERE kind = 'artists' LIMIT 10
    """).fetchall()
    if missing:
        raise ValueError("Missing listed or credited artists: " + ", ".join(r[0] for r in missing))


def batches(stage: sqlite3.Connection, batch_size: int) -> Iterator[str]:
    # Artist rows must exist before the credit foreign keys can reference them.
    for group in ("artists", "albums", "songs"):
        query = "SELECT data FROM entity WHERE kind = ? ORDER BY mbid"
        if group == "songs":
            query = """
                SELECT CASE WHEN release IS NULL THEN data
                       ELSE json_set(data, '$.artwork_release_mbid', release) END
                FROM entity LEFT JOIN artwork ON recording = mbid WHERE kind = ? ORDER BY mbid
            """
        rows = stage.execute(query, (group,))
        for batch in batched(rows, batch_size):
            yield "[" + ",".join(row[0] for row in batch) + "]"
