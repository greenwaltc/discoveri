"""Project search entities and stream rows in dependency order."""

from pathlib import Path

import psycopg
from psycopg import sql

from .canonical import copy_redirects
from .reporting import event

GROUPS = {"artists": "artist", "albums": "release_group", "songs": "recording"}
EXPORT_COLUMNS = sql.SQL(
    "group_name, mbid, name, subtype, aliases, artwork_release_mbid, mbids, names, join_phrases"
)
ARTWORK_EXPORT = """
    COPY (
        SELECT editions.gid, g.gid
        FROM (SELECT DISTINCT gid, release_group FROM pg_temp.artwork) AS editions
        JOIN mb.release_group AS g ON g.id = editions.release_group
    ) TO STDOUT
"""
RELAY_BUFFER_BYTES = 64 * 1024


def relay_copy(exported: psycopg.Copy, staged: psycopg.Copy) -> int:
    pending = bytearray()
    transferred = 0
    for block in exported:
        pending.extend(block)
        if len(pending) >= RELAY_BUFFER_BYTES:
            staged.write(pending)
            transferred += len(pending)
            pending.clear()
    if pending:
        staged.write(pending)
        transferred += len(pending)
    return transferred


def prepare_scope(db: psycopg.Connection, listed: list[str]) -> None:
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
    db.execute("CREATE TEMP TABLE canonical_scope_targets (mbid uuid PRIMARY KEY)")
    db.execute(Path(__file__).with_name("scope.sql").read_text())


def prepare(db: psycopg.Connection, listed: list[str], redirects: Path | None = None) -> None:
    prepare_scope(db, listed)
    if redirects is not None and listed:
        event("canonical_scope_expanded", target_count=add_scope_targets(db, redirects))
    db.execute(Path(__file__).with_name("projection.sql").read_text())


def add_scope_targets(db: psycopg.Connection, archive: Path) -> int:
    """Include redirect destinations and their credits in a newly projected subset."""
    db.execute("""
        CREATE TEMP TABLE canonical_recording_input (source uuid, target uuid, release uuid);
        CREATE TEMP TABLE canonical_release_input (source uuid, target uuid, release_group uuid);
    """)
    copy_redirects(db, archive)
    db.execute("""
        CREATE INDEX ON pg_temp.canonical_recording_input(source);
        ANALYZE pg_temp.canonical_recording_input;
    """)
    inserted = db.execute("""
        WITH RECURSIVE destinations(mbid) AS (
            SELECT d.target FROM selected_recordings AS r
            JOIN pg_temp.canonical_recording_input AS d ON d.source = r.gid
            WHERE d.target <> d.source
            UNION
            SELECT d.target FROM destinations AS t
            JOIN pg_temp.canonical_recording_input AS d ON d.source = t.mbid
            WHERE d.target <> d.source
        )
        INSERT INTO canonical_scope_targets SELECT mbid FROM destinations
    """).rowcount
    db.execute("DROP TABLE pg_temp.canonical_recording_input, pg_temp.canonical_release_input")
    return inserted


def bounds(
    db: psycopg.Connection, table: str, selected: str | None = None
) -> tuple[int | None, int | None]:
    relation, key = (("pg_temp", selected), "source_id") if selected else (("mb", table), "id")
    bounds = db.execute(
        sql.SQL("SELECT min({key}), max({key}) FROM {table}").format(
            key=sql.Identifier(key), table=sql.Identifier(*relation)
        )
    ).fetchone()
    assert bounds is not None
    return bounds[0], bounds[1]


def export_query(group: str) -> sql.Composed:
    return sql.SQL(
        "COPY (SELECT {} FROM pg_temp.{} WHERE source_id BETWEEN %s AND %s) TO STDOUT"
    ).format(EXPORT_COLUMNS, sql.Identifier(group))
