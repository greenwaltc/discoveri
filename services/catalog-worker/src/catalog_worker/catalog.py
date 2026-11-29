"""Select searchable entities, keeping the MBID lookup and duplicate set on disk."""

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from itertools import batched
from pathlib import Path
from time import monotonic
from typing import Any, TypedDict
from uuid import UUID

import yaml

from .archives import ENTITIES
from .reporting import PROGRESS_INTERVAL_SECONDS, event
from .source import InvalidRecord

type Counts = dict[str, dict[str, int]]
GROUP = {"recording": "songs", "release": "songs", "release-group": "albums", "artist": "artists"}


class Credit(TypedDict):
    mbid: str
    name: str
    joinphrase: str


class Entity(TypedDict):
    group_name: str
    mbid: str
    display_name: str
    subtype: str
    aliases: list[str]
    credits: list[Credit]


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


def mbid(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("Expected a MusicBrainz UUID")
    return str(UUID(value))


def name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonblank name or title")
    return value


def array(value: Any, field: str) -> list:
    if not isinstance(value, list):
        raise TypeError(f"Expected an array for {field}")
    return value


def entities(kind: str, row: dict) -> Iterator[dict]:
    """Pass through entity rows and expand release tracks using the underlying recording MBIDs."""
    if kind != "release":
        yield row
        return
    for position, medium in enumerate(array(row["media"], "media"), 1):
        if medium.get("pregap"):
            yield medium["pregap"]["recording"]
        # MusicBrainz omits the regular track list for empty media, even with data tracks.
        if "tracks" not in medium:
            track_count = medium.get("track-count")
            if type(track_count) is not int or track_count != 0:
                raise ValueError(f"medium {position}: missing tracks without a zero track-count")
        for track in array(medium.get("tracks", []), f"medium {position} tracks"):
            yield track["recording"]
        for track in array(medium.get("data-tracks", []), "data-tracks"):
            yield track["recording"]


def select(
    stage: sqlite3.Connection, group: str, row: dict, listed: set[str] | None
) -> Entity | None:
    """In subset mode, collaborators can resolve credits without selecting more music."""
    entity_id = mbid(row["id"])
    credits: list[Credit] = []
    if group == "artists":
        if (
            listed is not None
            and not stage.execute("SELECT 1 FROM needed WHERE mbid = ?", (entity_id,)).fetchone()
        ):
            return None
        title = name(row["name"])
        subtype = name(row.get("type") or "Unknown")
    else:
        subtype = "Recording" if group == "songs" else row["primary-type"]
        if group == "albums" and subtype not in ("Album", "EP"):
            return None
        for credit in array(row["artist-credit"], "artist-credit"):
            join = credit["joinphrase"]
            if not isinstance(join, str):
                raise TypeError("Expected a string credit joinphrase")
            credits.append(
                {
                    "mbid": mbid(credit["artist"]["id"]),
                    "name": name(credit["name"]),
                    "joinphrase": join,
                }
            )
        if not credits:
            raise ValueError("Expected a recording or release-group artist credit")
        if listed is not None and not any(c["mbid"] in listed for c in credits):
            return None
        title = name(row["title"])
    aliases = list(
        dict.fromkeys(name(alias["name"]) for alias in array(row.get("aliases", []), "aliases"))
    )
    return {
        "group_name": group,
        "mbid": entity_id,
        "display_name": title,
        "subtype": subtype,
        "aliases": aliases,
        "credits": credits,
    }


def collect(
    stage: sqlite3.Connection,
    read_records: Callable[[str], Iterator[tuple[int, dict[str, Any]]]],
    listed: set[str] | None,
    counts: Counts,
) -> None:
    stage.executescript("""
        CREATE TABLE entity (kind TEXT, mbid TEXT, data TEXT, PRIMARY KEY(kind, mbid)) WITHOUT ROWID;
        CREATE TABLE artwork (recording TEXT PRIMARY KEY, unofficial INTEGER, date_key TEXT,
                              release TEXT) WITHOUT ROWID;
        CREATE TABLE needed (mbid TEXT PRIMARY KEY) WITHOUT ROWID;
    """)
    stage.executemany("INSERT INTO needed VALUES (?)", ((i,) for i in listed or ()))
    for kind in ENTITIES:
        group = GROUP[kind]
        tally = counts[group]
        number = 0
        row: dict[str, Any] = {}
        started = last_report = monotonic()
        archive = f"{kind}.tar.xz"
        event("archive_started", archive=archive)
        try:
            for number, row in read_records(kind):
                # ISO partial dates sort by year, month and day. Unknown dates sort last.
                if kind == "release":
                    release = mbid(row["id"])
                    date_key = row.get("date") or "~"
                    unofficial = row.get("status") != "Official"
                for raw in entities(kind, row):
                    tally["input"] += 1
                    entity = select(stage, group, raw, listed)
                    if entity is None:
                        continue
                    tally["included"] += 1
                    if kind == "release":
                        stage.execute(
                            """INSERT INTO artwork VALUES (?, ?, ?, ?)
                               ON CONFLICT(recording) DO UPDATE SET unofficial=excluded.unofficial,
                                   date_key=excluded.date_key, release=excluded.release
                               WHERE (excluded.unofficial, excluded.date_key, excluded.release)
                                   < (artwork.unofficial, artwork.date_key, artwork.release)""",
                            (entity["mbid"], unofficial, date_key, release),
                        )
                    inserted = stage.execute(
                        "INSERT OR IGNORE INTO entity VALUES (?, ?, ?)",
                        (group, entity["mbid"], json.dumps(entity)),
                    )
                    if inserted.rowcount:
                        tally["emitted"] += 1
                        if listed is not None:
                            stage.executemany(
                                "INSERT OR IGNORE INTO needed VALUES (?)",
                                ((c["mbid"],) for c in entity["credits"]),
                            )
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
        except InvalidRecord:
            tally["rejected"] += 1
            raise
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            tally["rejected"] += 1
            reason = (
                f"missing required field {error}" if isinstance(error, KeyError) else str(error)
            )
            raise InvalidRecord(kind, number, reason, row.get("id")) from error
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
