from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
import logging
from typing import Any
from uuid import UUID

import psycopg

from app import db
from app import metrics
from app.api import fingerprint_response
from app.models import SimilarArtist, SimilarArtistsResponse
from app.repositories import (
    ArtistRepository,
    CrawlQueueRepository,
    FetchRunRepository,
    SimilarityEdgeRepository,
)
from app.types import DISCOVERY_JOB_TYPE

_logger = logging.getLogger(__name__)


DEFAULT_RETIRE_AFTER_MISSES = 2
DEFAULT_DISCOVERY_PRIORITY = 1.0


@dataclass(frozen=True)
class EdgeClassification:
    """Pure diff of fetched neighbors against currently active local edges."""

    new_edge_mbids: tuple[UUID, ...]
    unchanged_edge_mbids: tuple[UUID, ...]
    changed_edge_mbids: tuple[UUID, ...]
    missing_edge_mbids: tuple[UUID, ...]


@dataclass(frozen=True)
class ReconciliationResult:
    """Outcome summary for reconciling one fetched similar-artists response."""

    artist_mbid: UUID
    fetch_run_id: int
    neighbor_count: int
    source_artist_changed: bool
    discovered_artist_mbids: tuple[UUID, ...]
    enqueued_artist_mbids: tuple[UUID, ...]
    new_edge_mbids: tuple[UUID, ...]
    unchanged_edge_mbids: tuple[UUID, ...]
    changed_edge_mbids: tuple[UUID, ...]
    missing_edge_mbids: tuple[UUID, ...]
    retired_edge_mbids: tuple[UUID, ...]


def prepare_neighbors_for_reconciliation(
    source_artist_mbid: UUID,
    neighbors: list[SimilarArtist],
) -> list[dict[str, Any]]:
    """Normalize, deduplicate, and drop invalid neighbor rows before persistence."""
    prepared_neighbors: list[dict[str, Any]] = []
    seen_artist_mbids: set[UUID] = set()

    for fallback_rank, neighbor in enumerate(neighbors, start=1):
        target_artist_mbid = neighbor.artist_mbid
        if target_artist_mbid == source_artist_mbid:
            continue
        if target_artist_mbid in seen_artist_mbids:
            continue

        seen_artist_mbids.add(target_artist_mbid)
        prepared_neighbors.append(
            {
                "artist_mbid": target_artist_mbid,
                "score": neighbor.score,
                "rank": neighbor.rank or fallback_rank,
                "artist_name": neighbor.artist_name,
            }
        )

    return prepared_neighbors


def classify_similarity_edges(
    existing_active_edges: list[dict[str, Any]],
    fetched_neighbors: list[dict[str, Any]],
) -> EdgeClassification:
    """Classify fetched neighbors as new, unchanged, changed, or currently missing."""
    existing_by_target = {
        UUID(str(edge["target_artist_mbid"])): edge for edge in existing_active_edges
    }
    fetched_by_target = {
        UUID(str(neighbor["artist_mbid"])): neighbor for neighbor in fetched_neighbors
    }

    new_edge_mbids: list[UUID] = []
    unchanged_edge_mbids: list[UUID] = []
    changed_edge_mbids: list[UUID] = []

    for target_artist_mbid, fetched_neighbor in fetched_by_target.items():
        existing_edge = existing_by_target.get(target_artist_mbid)
        if existing_edge is None:
            new_edge_mbids.append(target_artist_mbid)
            continue

        if _edge_matches(existing_edge, fetched_neighbor):
            unchanged_edge_mbids.append(target_artist_mbid)
        else:
            changed_edge_mbids.append(target_artist_mbid)

    missing_edge_mbids = [
        target_artist_mbid
        for target_artist_mbid in existing_by_target
        if target_artist_mbid not in fetched_by_target
    ]

    return EdgeClassification(
        new_edge_mbids=tuple(new_edge_mbids),
        unchanged_edge_mbids=tuple(unchanged_edge_mbids),
        changed_edge_mbids=tuple(changed_edge_mbids),
        missing_edge_mbids=tuple(missing_edge_mbids),
    )


def reconcile_similar_artists_response(
    connection: psycopg.Connection,
    response: SimilarArtistsResponse,
    *,
    source_discovery_depth: int | None = 0,
    enqueue_discovered_artists: bool = True,
    discovery_job_type: DISCOVERY_JOB_TYPE = DISCOVERY_JOB_TYPE.EXPLORATION,
    discovery_priority: float = DEFAULT_DISCOVERY_PRIORITY,
    retire_after_misses: int = DEFAULT_RETIRE_AFTER_MISSES,
    fetch_run_id: int | None = None,
    manage_transaction: bool = True,
) -> ReconciliationResult:
    """Persist a fetched similar-artists response and return its reconciliation summary."""
    artist_repository = ArtistRepository(connection)
    edge_repository = SimilarityEdgeRepository(connection)
    queue_repository = CrawlQueueRepository(connection)
    fetch_run_repository = FetchRunRepository(connection)

    prepared_neighbors = prepare_neighbors_for_reconciliation(
        response.artist_mbid,
        response.similar_artists,
    )

    transaction_context = db.transaction(connection) if manage_transaction else nullcontext()
    with transaction_context:
        source_artist = artist_repository.get_artist(response.artist_mbid)
        effective_source_depth = _resolve_source_depth(
            source_artist,
            source_discovery_depth,
        )
        discovered_neighbor_depth = (
            effective_source_depth + 1 if effective_source_depth is not None else None
        )

        artist_repository.upsert_artist(
            response.artist_mbid,
            discovery_depth=effective_source_depth,
            crawl_status="queued",
        )

        existing_neighbor_mbids = artist_repository.list_existing_artist_mbids(
            [UUID(str(neighbor["artist_mbid"])) for neighbor in prepared_neighbors]
        )
        existing_active_edges = edge_repository.list_active_edges_for_source(
            response.artist_mbid
        )
        classification = classify_similarity_edges(
            existing_active_edges,
            prepared_neighbors,
        )

        discovered_artist_mbids = tuple(
            UUID(str(neighbor["artist_mbid"]))
            for neighbor in prepared_neighbors
            if UUID(str(neighbor["artist_mbid"])) not in existing_neighbor_mbids
        )

        artist_metadata_by_mbid = {
            UUID(str(neighbor["artist_mbid"])): {
                "artist_name": str(neighbor["artist_name"]),
                "metadata_source": "listenbrainz",
            }
            for neighbor in prepared_neighbors
            if neighbor.get("artist_name")
        }

        if fetch_run_id is None:
            fetch_run_id = fetch_run_repository.start_run(response.artist_mbid)

        artist_repository.upsert_artists(
            [UUID(str(neighbor["artist_mbid"])) for neighbor in prepared_neighbors],
            discovery_depth=discovered_neighbor_depth,
            artist_metadata_by_mbid=artist_metadata_by_mbid,
        )
        edge_repository.upsert_edges(response.artist_mbid, prepared_neighbors)
        edge_repository.mark_edges_missing(
            response.artist_mbid,
            classification.missing_edge_mbids,
            retire_after_misses=retire_after_misses,
        )

        retired_edge_mbids = _resolve_retired_edges(
            connection,
            response.artist_mbid,
            classification.missing_edge_mbids,
        )
        source_artist_changed = bool(
            classification.new_edge_mbids
            or classification.changed_edge_mbids
            or retired_edge_mbids
        )

        artist_repository.mark_fetch_succeeded(
            response.artist_mbid,
            changed=source_artist_changed,
        )

        enqueued_artist_mbids: list[UUID] = []
        if enqueue_discovered_artists and discovered_artist_mbids:
            enqueued_artist_mbids.extend(
                queue_repository.enqueue_artists(
                    [
                        (
                            artist_mbid,
                            {
                                "discovered_from": str(response.artist_mbid),
                                "discovery_depth": discovered_neighbor_depth,
                            },
                        )
                        for artist_mbid in discovered_artist_mbids
                    ],
                    job_type=discovery_job_type,
                    priority=discovery_priority,
                )
            )

        fetch_run_repository.finish_run(
            fetch_run_id,
            status="succeeded",
            neighbor_count=len(prepared_neighbors),
            http_status=200,
            response_fingerprint=fingerprint_response(response.raw_payload),
        )

    result = ReconciliationResult(
        artist_mbid=response.artist_mbid,
        fetch_run_id=fetch_run_id,
        neighbor_count=len(prepared_neighbors),
        source_artist_changed=source_artist_changed,
        discovered_artist_mbids=discovered_artist_mbids,
        enqueued_artist_mbids=tuple(enqueued_artist_mbids),
        new_edge_mbids=classification.new_edge_mbids,
        unchanged_edge_mbids=classification.unchanged_edge_mbids,
        changed_edge_mbids=classification.changed_edge_mbids,
        missing_edge_mbids=classification.missing_edge_mbids,
        retired_edge_mbids=retired_edge_mbids,
    )
    metrics.record_reconcile()
    _logger.info(
        "reconcile_succeeded artist_mbid=%s fetch_run_id=%s neighbors=%s "
        "new_edges=%s unchanged=%s changed=%s missing=%s retired=%s "
        "discovered=%s enqueued=%s source_changed=%s",
        response.artist_mbid,
        fetch_run_id,
        result.neighbor_count,
        len(result.new_edge_mbids),
        len(result.unchanged_edge_mbids),
        len(result.changed_edge_mbids),
        len(result.missing_edge_mbids),
        len(result.retired_edge_mbids),
        len(result.discovered_artist_mbids),
        len(result.enqueued_artist_mbids),
        result.source_artist_changed,
    )
    return result


def _edge_matches(existing_edge: dict[str, Any], fetched_neighbor: dict[str, Any]) -> bool:
    """Return whether an existing active edge matches the newly fetched neighbor row."""
    return (
        existing_edge.get("similarity_score") == fetched_neighbor.get("score")
        and existing_edge.get("similarity_rank") == fetched_neighbor.get("rank")
    )


def _resolve_source_depth(
    source_artist: dict[str, Any] | None,
    source_discovery_depth: int | None,
) -> int | None:
    """Pick the most specific known discovery depth for the source artist."""
    if source_artist is None:
        return source_discovery_depth

    stored_depth = source_artist.get("discovery_depth")
    if stored_depth is None:
        return source_discovery_depth
    if source_discovery_depth is None:
        return int(stored_depth)
    return min(int(stored_depth), source_discovery_depth)


def _resolve_retired_edges(
    connection: psycopg.Connection,
    source_artist_mbid: UUID,
    missing_edge_mbids: tuple[UUID, ...],
) -> tuple[UUID, ...]:
    """Return the subset of missing edges that became inactive after this fetch."""
    if not missing_edge_mbids:
        return ()

    edge_repository = SimilarityEdgeRepository(connection)
    all_edges = edge_repository.list_edges_for_source(source_artist_mbid)
    retired_edge_mbids: list[UUID] = []

    for edge in all_edges:
        target_artist_mbid = UUID(str(edge["target_artist_mbid"]))
        if target_artist_mbid not in missing_edge_mbids:
            continue
        if _is_edge_active(edge):
            continue
        retired_edge_mbids.append(target_artist_mbid)

    return tuple(retired_edge_mbids)


def _is_edge_active(edge: dict[str, Any]) -> bool:
    """Return whether a persisted edge row is currently active."""
    is_active = edge.get("is_active")
    if isinstance(is_active, bool):
        return is_active
    return bool(int(is_active))
