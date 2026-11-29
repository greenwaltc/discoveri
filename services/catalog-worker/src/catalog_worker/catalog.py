"""Select searchable entities, keeping the MBID lookup and duplicate set on disk."""

import hashlib
import sqlite3
from collections.abc import Callable, Generator, Iterable
from contextlib import ExitStack, closing
from itertools import batched
from pathlib import Path
from time import monotonic

import yaml

from .archives import ENTITIES
from .normalization import GROUP, mbid, normalize
from .release import DEFAULT_RELEASE_WORKERS, release_records
from .reporting import PROGRESS_INTERVAL_SECONDS, event
from .song_partitions import SongPartitions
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
    *,
    scratch: Path,
) -> list[Path]:
    stage.executescript("""
        CREATE TABLE entity (kind TEXT, mbid TEXT, data TEXT, PRIMARY KEY(kind, mbid)) WITHOUT ROWID;
        CREATE TABLE needed (mbid TEXT PRIMARY KEY) WITHOUT ROWID;
    """)
    stage.executemany("INSERT INTO needed VALUES (?)", ((i,) for i in listed or ()))

    def artist_needed(entity_id: str) -> bool:
        return (
            stage.execute("SELECT 1 FROM needed WHERE mbid = ?", (entity_id,)).fetchone()
            is not None
        )

    def remember_artists(artists: Iterable[str]) -> None:
        stage.executemany("INSERT OR IGNORE INTO needed VALUES (?)", ((mbid,) for mbid in artists))

    song_files = []
    with ExitStack() as handles:
        partitions = SongPartitions(scratch / "songs", handles)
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
                        if group == "songs" and record.entities:
                            artwork = record.artwork
                            if artwork is not None and not isinstance(artwork[1], str):
                                # Retain the old TEXT affinity for numeric dates from local fixtures.
                                date = stage.execute(
                                    "SELECT CAST(? AS TEXT)", (artwork[1],)
                                ).fetchone()[0]
                                artwork = (artwork[0], date, artwork[2])
                            partitions.append(record.entities, artwork)
                        elif group != "songs":
                            for entity in record.entities:
                                inserted = stage.execute(
                                    "INSERT OR IGNORE INTO entity VALUES (?, ?, ?)",
                                    (group, entity.mbid, entity.data),
                                )
                                if inserted.rowcount:
                                    tally["emitted"] += 1
                                    if entity.credited_artists:
                                        remember_artists(entity.credited_artists)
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
            if kind == "release":
                # Recording and release are both complete. Collect winning credits before scanning artists.
                for path, emitted in partitions.finish(
                    remember_artists if listed is not None else None
                ):
                    song_files.append(path)
                    tally["emitted"] += emitted
                stage.commit()
    missing = stage.execute("""
        SELECT mbid FROM needed EXCEPT SELECT mbid FROM entity WHERE kind = 'artists' LIMIT 10
    """).fetchall()
    if missing:
        raise ValueError("Missing listed or credited artists: " + ", ".join(r[0] for r in missing))

    return song_files


def _song_rows(song_files: Iterable[Path]) -> Generator[bytes]:
    for path in song_files:
        with path.open("rb") as songs:
            for row in songs:
                yield row[:-1]


def batches(
    stage: sqlite3.Connection, batch_size: int, song_files: Iterable[Path]
) -> Generator[str]:
    # Artist rows must exist before the credit foreign keys can reference them.
    for group in ("artists", "albums"):
        rows = stage.execute("SELECT data FROM entity WHERE kind = ? ORDER BY mbid", (group,))
        for batch in batched(rows, batch_size):
            yield "[" + ",".join(row[0] for row in batch) + "]"

    with closing(_song_rows(song_files)) as songs:
        for batch in batched(songs, batch_size):
            yield (b"[" + b",".join(batch) + b"]").decode("ascii")
