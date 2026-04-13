from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import requests

from app import metrics
from app.config import Settings, get_settings
from app.models import SimilarArtist, SimilarArtistsResponse

_logger = logging.getLogger(__name__)


DEFAULT_SIMILAR_ARTIST_ALGORITHM = (
    "session_based_days_9000_session_300_contribution_5_threshold_15_limit_50_skip_30"
)


class ListenBrainzAPIError(RuntimeError):
    """Raised when the ListenBrainz similar-artists request cannot be completed."""

    pass


class ListenBrainzAPIClient:
    def __init__(
        self,
        settings: Settings | None = None,
        session: requests.Session | None = None,
    ) -> None:
        """Create a minimal ListenBrainz similar-artists API client."""
        self.settings = settings or get_settings()
        self.session = session or requests.Session()
        self._next_request_at = 0.0

    def fetch_similar_artists(
        self,
        artist_mbid: UUID,
        *,
        algorithm: str = DEFAULT_SIMILAR_ARTIST_ALGORITHM,
    ) -> SimilarArtistsResponse:
        """Fetch and normalize similar-artist data for one artist MBID."""
        last_error: Exception | None = None

        for attempt in range(1, self.settings.request_max_retries + 1):
            try:
                t0 = time.monotonic()
                payload = self._get_similar_artists(artist_mbid, algorithm=algorithm)
                latency = time.monotonic() - t0
                result = self._normalize_response(
                    artist_mbid,
                    payload,
                    algorithm=algorithm,
                )
                metrics.record_fetch_success(latency_seconds=latency)
                return result
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                if attempt >= self.settings.request_max_retries:
                    break
                time.sleep(self.settings.request_backoff_seconds * attempt)

        metrics.record_fetch_failure()
        if last_error is not None:
            _logger.warning(
                "listenbrainz_similar_artists_exhausted_retries artist_mbid=%s "
                "max_attempts=%s error=%s",
                artist_mbid,
                self.settings.request_max_retries,
                last_error,
                exc_info=last_error,
            )
        raise ListenBrainzAPIError(
            f"Failed to fetch similar artists for {artist_mbid}"
        ) from last_error

    def _respect_rate_limit(self) -> None:
        now = time.monotonic()
        wait_seconds = max(0.0, self._next_request_at - now)
        if wait_seconds > 0:
            time.sleep(wait_seconds)
            now = time.monotonic()

        self._next_request_at = now + self.settings.request_min_interval_seconds

    def _get_similar_artists(
        self,
        artist_mbid: UUID,
        *,
        algorithm: str,
    ) -> dict[str, Any] | list[Any]:
        metrics.record_fetch_attempt()
        self._respect_rate_limit()
        t0 = time.monotonic()
        url = f"{self.settings.listenbrainz_base_url}/similar-artists/json"
        try:
            response = self.session.get(
                url,
                params={
                    "artist_mbids": str(artist_mbid),
                    "algorithm": algorithm,
                },
                headers={
                    "Accept": "application/json",
                },
                timeout=self.settings.request_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, (dict, list)):
                raise ValueError("Unexpected API payload type")
            elapsed = time.monotonic() - t0
            _logger.info(
                "listenbrainz_similar_artists_ok artist_mbid=%s http_status=%s "
                "latency_ms=%.1f path=/similar-artists/json",
                artist_mbid,
                response.status_code,
                elapsed * 1000.0,
            )
            return payload
        except requests.Timeout as exc:
            elapsed = time.monotonic() - t0
            _logger.warning(
                "listenbrainz_similar_artists_timeout artist_mbid=%s latency_ms=%.1f",
                artist_mbid,
                elapsed * 1000.0,
                exc_info=True,
            )
            raise exc
        except requests.RequestException as exc:
            elapsed = time.monotonic() - t0
            status = getattr(getattr(exc, "response", None), "status_code", None)
            _logger.warning(
                "listenbrainz_similar_artists_http_error artist_mbid=%s "
                "http_status=%s latency_ms=%.1f",
                artist_mbid,
                status,
                elapsed * 1000.0,
                exc_info=True,
            )
            raise exc

    def _normalize_response(
        self,
        artist_mbid: UUID,
        payload: dict[str, Any] | list[Any],
        *,
        algorithm: str,
    ) -> SimilarArtistsResponse:
        raw_neighbors = self._extract_neighbors(payload)
        normalized_neighbors: list[SimilarArtist] = []

        for rank, item in enumerate(raw_neighbors, start=1):
            if not isinstance(item, dict):
                continue

            neighbor_mbid = item.get("artist_mbid") or item.get("similar_artist_mbid")
            if not neighbor_mbid:
                continue

            normalized_neighbors.append(
                SimilarArtist(
                    artist_mbid=UUID(str(neighbor_mbid)),
                    score=self._coerce_float(item.get("score")),
                    rank=self._coerce_int(item.get("rank")) or rank,
                    artist_name=item.get("name") or item.get("artist_name"),
                    raw_payload=item,
                )
            )

        return SimilarArtistsResponse(
            artist_mbid=artist_mbid,
            similar_artists=normalized_neighbors,
            fetched_at=datetime.now(UTC),
            algorithm=algorithm,
            raw_payload=payload,
        )

    @staticmethod
    def _extract_neighbors(payload: dict[str, Any] | list[Any]) -> list[Any]:
        if isinstance(payload, list):
            return payload

        if isinstance(payload.get("payload"), dict):
            nested = payload["payload"]
            if isinstance(nested.get("similar_artists"), list):
                return nested["similar_artists"]

        if isinstance(payload.get("similar_artists"), dict):
            nested = payload["similar_artists"]
            if isinstance(nested.get("similar_artists"), list):
                return nested["similar_artists"]

        if isinstance(payload.get("similar_artists"), list):
            return payload["similar_artists"]

        if isinstance(payload.get("artists"), list):
            return payload["artists"]

        return []

    @staticmethod
    def _coerce_float(value: Any) -> float | None:
        if value is None or value == "":
            return None
        return float(value)

    @staticmethod
    def _coerce_int(value: Any) -> int | None:
        if value is None or value == "":
            return None
        return int(value)


def fingerprint_response(payload: Any) -> str:
    """Return a stable SHA-256 fingerprint for a JSON-compatible payload."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def serialize_similar_artists_response(
    response: SimilarArtistsResponse,
) -> list[dict[str, Any]]:
    """Serialize a normalized similar-artists response for CLI output or tests."""
    return [
        {
            "artist_mbid": str(artist.artist_mbid),
            "artist_name": artist.artist_name,
            "score": artist.score,
            "rank": artist.rank,
        }
        for artist in response.similar_artists
    ]
