from __future__ import annotations

from contextlib import closing
import json
from typing import Any
from uuid import UUID

from app import db
from app.api import (
    ListenBrainzAPIClient,
    serialize_similar_artists_response,
)
from app.models import SimilarArtistsResponse
from app.reconcile import reconcile_similar_artists_response


DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT = 25


def limit_similar_artists_response(
    response: SimilarArtistsResponse,
    max_neighbors: int,
) -> SimilarArtistsResponse:
    """Return a copy of the response limited to the first N similar artists."""
    return SimilarArtistsResponse(
        artist_mbid=response.artist_mbid,
        similar_artists=response.similar_artists[:max_neighbors],
        fetched_at=response.fetched_at,
        algorithm=response.algorithm,
        raw_payload=response.raw_payload,
    )


def fetch_once_payload(
    client: ListenBrainzAPIClient,
    artist_mbid: UUID,
    *,
    max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
) -> list[dict[str, Any]]:
    """Fetch similar artists once and return a JSON-serializable payload."""
    response = limit_similar_artists_response(
        client.fetch_similar_artists(artist_mbid),
        max_neighbors,
    )
    return serialize_similar_artists_response(response)


def fetch_once_json(
    client: ListenBrainzAPIClient,
    artist_mbid: UUID,
    *,
    max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
) -> str:
    """Fetch similar artists once and return pretty-printed JSON output."""
    return json.dumps(
        fetch_once_payload(client, artist_mbid, max_neighbors=max_neighbors),
        indent=2,
    )


def fetch_once_with_in_memory_persistence(
    client: ListenBrainzAPIClient,
    artist_mbid: UUID,
    *,
    max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
) -> dict[str, Any]:
    """Fetch neighbors once, persist them to the in-memory DB, and read them back."""
    response = limit_similar_artists_response(
        client.fetch_similar_artists(artist_mbid),
        max_neighbors,
    )
    persisted_neighbors = serialize_similar_artists_response(response)

    with closing(db.create_in_memory_connection()) as connection:
        result = reconcile_similar_artists_response(
            connection,
            response,
            source_discovery_depth=0,
        )

        with db.open_cursor(connection) as cursor:
            cursor.execute("SELECT COUNT(*) AS artist_count FROM artists")
            artist_count = int(cursor.fetchone()["artist_count"])
            cursor.execute(
                "SELECT COUNT(*) AS edge_count FROM artist_similarity_edges"
            )
            edge_count = int(cursor.fetchone()["edge_count"])
            cursor.execute("SELECT COUNT(*) AS queue_count FROM crawl_queue")
            queue_count = int(cursor.fetchone()["queue_count"])

        return {
            "fetched_neighbors": persisted_neighbors,
            "in_memory_verification": {
                "artist_count": artist_count,
                "edge_count": edge_count,
                "queue_count": queue_count,
                "reconciliation": {
                    "neighbor_count": result.neighbor_count,
                    "source_artist_changed": result.source_artist_changed,
                    "discovered_artist_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.discovered_artist_mbids
                    ],
                    "enqueued_artist_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.enqueued_artist_mbids
                    ],
                    "new_edge_mbids": [
                        str(artist_mbid) for artist_mbid in result.new_edge_mbids
                    ],
                    "unchanged_edge_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.unchanged_edge_mbids
                    ],
                    "changed_edge_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.changed_edge_mbids
                    ],
                    "missing_edge_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.missing_edge_mbids
                    ],
                    "retired_edge_mbids": [
                        str(artist_mbid)
                        for artist_mbid in result.retired_edge_mbids
                    ],
                },
                "source_artist": _fetch_one_row(
                    connection,
                    "SELECT * FROM artists WHERE artist_mbid = ?",
                    (str(artist_mbid),),
                ),
                "stored_edges": _fetch_all_rows(
                    connection,
                    """
                    SELECT * FROM artist_similarity_edges
                    WHERE source_artist_mbid = ?
                    ORDER BY similarity_rank ASC, target_artist_mbid ASC
                    """,
                    (str(artist_mbid),),
                ),
                "queue_jobs": _fetch_all_rows(
                    connection,
                    """
                    SELECT * FROM crawl_queue
                    ORDER BY id ASC
                    """,
                    (),
                ),
                "fetch_run": _fetch_one_row(
                    connection,
                    "SELECT * FROM artist_fetch_runs WHERE id = ?",
                    (result.fetch_run_id,),
                ),
            },
        }


def fetch_once_with_in_memory_persistence_json(
    client: ListenBrainzAPIClient,
    artist_mbid: UUID,
    *,
    max_neighbors: int = DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
) -> str:
    """Fetch once, persist to the in-memory DB, and return a JSON summary."""
    return json.dumps(
        fetch_once_with_in_memory_persistence(
            client,
            artist_mbid,
            max_neighbors=max_neighbors,
        ),
        indent=2,
    )


def _fetch_one_row(
    connection: Any,
    sql: str,
    parameters: tuple[Any, ...],
) -> dict[str, Any] | None:
    """Fetch a single SQLite row and convert it to a plain dictionary."""
    with db.open_cursor(connection) as cursor:
        cursor.execute(sql, parameters)
        row = cursor.fetchone()
    return dict(row) if row is not None else None


def _fetch_all_rows(
    connection: Any,
    sql: str,
    parameters: tuple[Any, ...],
) -> list[dict[str, Any]]:
    """Fetch all SQLite rows for a query and convert them to plain dictionaries."""
    with db.open_cursor(connection) as cursor:
        cursor.execute(sql, parameters)
        rows = cursor.fetchall()
    return [dict(row) for row in rows]
