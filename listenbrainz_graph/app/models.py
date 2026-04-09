from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID
from app.types import DISCOVERY_JOB_TYPE


@dataclass(frozen=True)
class SimilarArtist:
    """Normalized similar-artist row returned by the ListenBrainz dataset hoster."""

    artist_mbid: UUID
    score: float | None = None
    rank: int | None = None
    artist_name: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SimilarArtistsResponse:
    """Normalized ListenBrainz response for one source artist MBID."""

    artist_mbid: UUID
    similar_artists: list[SimilarArtist]
    fetched_at: datetime
    algorithm: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FetchRunRecord:
    """Minimal typed view of a stored fetch-run record."""

    id: int
    artist_mbid: UUID
    status: str
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass(frozen=True)
class CrawlJobRecord:
    """Typed view of a claimed or listed crawl-queue row."""

    id: int
    artist_mbid: UUID
    job_type: DISCOVERY_JOB_TYPE
    priority: float
    status: str
    attempts: int
    run_after: str | None = None
    claimed_at: str | None = None
    finished_at: str | None = None
    worker_id: str | None = None
    last_error: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
