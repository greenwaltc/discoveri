"""Project search entities and stream rows in dependency order."""

from collections.abc import Iterator
from pathlib import Path

import psycopg
from psycopg import sql

from .reporting import event

GROUPS = {"artists": "artist", "albums": "release_group", "songs": "recording"}
EXPORT_COLUMNS = sql.SQL(
    "group_name, mbid, name, subtype, aliases, artwork_release_mbid, mbids, names, join_phrases"
)


def prepare(db: psycopg.Connection, listed: list[str]) -> None:
    db.execute("CREATE TEMP TABLE selected_artists (id integer PRIMARY KEY)")
    if listed:
        # Use the current MBID when present. Redirects only help a requested, absent MBID.
        for requested, target in db.execute(
            """
            SELECT requested.gid, coalesce(a.id, replacement.id)
            FROM unnest(%s::uuid[]) AS requested(gid)
            LEFT JOIN mb.artist AS a USING (gid)
            LEFT JOIN mb.artist_gid_redirect AS redirect USING (gid)
            LEFT JOIN mb.artist AS replacement ON replacement.id = redirect.new_id
            """,
            (listed,),
        ):
            if target is None:
                event("allowlist_artist_missing", artist_mbid=str(requested))
            else:
                db.execute(
                    "INSERT INTO selected_artists VALUES (%s) ON CONFLICT DO NOTHING", (target,)
                )
    db.execute("CREATE TEMP TABLE scope (full_mode boolean NOT NULL)")
    db.execute("INSERT INTO scope VALUES (%s)", (not listed,))
    db.execute(Path(__file__).with_name("projection.sql").read_text())


def ranges(
    db: psycopg.Connection, table: str, width: int, selected: str | None = None
) -> Iterator[tuple[int, int]]:
    relation, key = (("pg_temp", selected), "source_id") if selected else (("mb", table), "id")
    bounds = db.execute(
        sql.SQL("SELECT min({key}), max({key}) FROM {table}").format(
            key=sql.Identifier(key), table=sql.Identifier(*relation)
        )
    ).fetchone()
    if bounds and bounds[0] is not None:
        first, last = bounds
        for start in range(first, last + 1, width):
            yield start, min(start + width - 1, last)


def export_query(group: str) -> sql.Composed:
    return sql.SQL(
        "COPY (SELECT {} FROM pg_temp.{} WHERE source_id BETWEEN %s AND %s) TO STDOUT"
    ).format(EXPORT_COLUMNS, sql.Identifier(group))
