"""Stream one typed batch through PostgreSQL COPY and merge it into the candidate."""

import json

import psycopg

COPY_INPUT = """
    COPY pg_temp.discoveri_catalog_input (
        group_name, mbid, display_name, subtype, aliases, artwork_release_mbid,
        artist_mbids, credited_names, join_phrases
    ) FROM STDIN
"""


def copy_batch(db: psycopg.Connection, candidate: int, batch: str) -> None:
    rows = json.loads(batch)
    # Stage and merge share a commit. PostgreSQL clears the input table at each commit.
    with db.transaction(), db.cursor() as cursor:
        with cursor.copy(COPY_INPUT) as stream:
            for row in rows:
                credits = row["credits"]
                stream.write_row(
                    (
                        row["group_name"],
                        row["mbid"],
                        row["display_name"],
                        row["subtype"],
                        row["aliases"],
                        row.get("artwork_release_mbid"),
                        [credit["mbid"] for credit in credits],
                        [credit["name"] for credit in credits],
                        [credit["joinphrase"] for credit in credits],
                    )
                )
        cursor.execute("SELECT ingestion.merge_copy_batch(%s)", (candidate,))
