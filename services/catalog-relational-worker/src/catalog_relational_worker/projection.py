"""Project search entities and stream rows in dependency order."""

from collections.abc import Generator
from pathlib import Path

import psycopg
from psycopg import sql

from .reporting import event

GROUPS = {"artists": "artist", "albums": "release_group", "songs": "recording"}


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


def batches(db: psycopg.Connection, group: str, size: int) -> Generator[list[tuple]]:
    # Server-side cursors keep both the destination bundle and the source reply bounded.
    query = sql.SQL("SELECT * FROM pg_temp.{}").format(sql.Identifier(group))
    with db.transaction(), db.cursor(name=f"export_{group}") as cursor:
        cursor.execute(query)
        while rows := cursor.fetchmany(size):
            yield rows
