"""Validate MusicBrainz records and retain the fields needed for catalog staging."""

import json
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple, TypedDict
from uuid import UUID

from .source import InvalidRecord, SourceLine, decode_line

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


class StagedEntity(NamedTuple):
    mbid: str
    data: str
    credited_artists: tuple[str, ...]


class NormalizedRecord(NamedTuple):
    line: int
    input_count: int
    entities: list[StagedEntity]
    artwork: tuple[bool, str, str] | None
    failure: tuple[str, str | None] | None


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
    group: str,
    row: dict,
    listed: set[str] | None,
    artist_needed: Callable[[str], bool] | None = None,
) -> Entity | None:
    """In subset mode, collaborators can resolve credits without selecting more music."""
    entity_id = mbid(row["id"])
    credits: list[Credit] = []
    if group == "artists":
        if artist_needed is not None and not artist_needed(entity_id):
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


def normalize(
    kind: str,
    source: SourceLine,
    listed: set[str] | None,
    artist_needed: Callable[[str], bool] | None = None,
) -> NormalizedRecord:
    """Keep prior occurrences on a failed release so counters still describe the source prefix."""
    number, line = source
    group = GROUP[kind]
    row: dict[str, Any] = {}
    input_count = 0
    entries: list[StagedEntity] = []
    artwork = None
    failure = None
    try:
        row = decode_line(kind, number, line)
        if kind == "release":
            # ISO partial dates sort by year, month and day. Unknown dates sort last.
            artwork = (row.get("status") != "Official", row.get("date") or "~", mbid(row["id"]))
        for raw in entities(kind, row):
            input_count += 1
            entity = select(group, raw, listed, artist_needed)
            if entity is not None:
                artists = tuple(c["mbid"] for c in entity["credits"]) if listed is not None else ()
                entries.append(StagedEntity(entity["mbid"], json.dumps(entity), artists))
    except InvalidRecord as error:
        failure = (error.reason, error.record_mbid)
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        reason = f"missing required field {error}" if isinstance(error, KeyError) else str(error)
        invalid = InvalidRecord(kind, number, reason, row.get("id"))
        failure = (invalid.reason, invalid.record_mbid)
    return NormalizedRecord(number, input_count, entries, artwork, failure)
