from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Callable

import requests


MUSICBRAINZ_BASE_URL = "https://musicbrainz.org/ws/2"
DEFAULT_USER_AGENT = "listenbrainz-graph/0.1 (local development)"


@dataclass(frozen=True)
class MusicBrainzArtistSearchResult:
    """Normalized MusicBrainz artist search result used by the CLI helper."""

    mbid: str
    name: str
    score: int | None = None
    disambiguation: str | None = None
    country: str | None = None
    artist_type: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


class MusicBrainzClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        base_url: str = MUSICBRAINZ_BASE_URL,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_seconds: float = 10.0,
        request_min_interval_seconds: float = 1.1,
        clock: Callable[[], float] | None = None,
        sleep_func: Callable[[float], None] | None = None,
    ) -> None:
        """Create a minimal MusicBrainz web-service client for artist search."""
        self.session = session or requests.Session()
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.request_min_interval_seconds = max(0.0, request_min_interval_seconds)
        self._clock = clock or time.monotonic
        self._sleep_func = sleep_func or time.sleep
        self._last_request_started_at: float | None = None

    def search_artists(
        self,
        search_text: str,
        *,
        limit: int = 10,
    ) -> list[MusicBrainzArtistSearchResult]:
        """Search MusicBrainz artists by name substring and return normalized results."""
        self._respect_rate_limit()
        response = self.session.get(
            f"{self.base_url}/artist",
            params={
                "query": build_artist_search_query(search_text),
                "fmt": "json",
                "limit": limit,
            },
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
            },
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Unexpected MusicBrainz payload type")

        artists = payload.get("artists", [])
        if not isinstance(artists, list):
            raise ValueError("Unexpected MusicBrainz artists payload")

        return [normalize_artist_search_result(item) for item in artists if isinstance(item, dict)]

    def _respect_rate_limit(self) -> None:
        """Sleep before the next request when the previous one started too recently."""
        now = self._clock()
        if self._last_request_started_at is None:
            self._last_request_started_at = now
            return

        elapsed = now - self._last_request_started_at
        remaining = self.request_min_interval_seconds - elapsed
        if remaining > 0:
            self._sleep_func(remaining)
            now = self._clock()

        self._last_request_started_at = now


def build_artist_search_query(search_text: str) -> str:
    """Build a MusicBrainz Lucene query targeting the artist name field."""
    trimmed = search_text.strip()
    if not trimmed:
        raise ValueError("Artist search text must not be empty")
    escaped = escape_lucene_term(trimmed)
    return f'artist:"{escaped}"'


def escape_lucene_term(value: str) -> str:
    """Escape special Lucene query characters in free-form user input."""
    special_chars = r'+-&|!(){}[]^"~*?:\/'
    escaped = []
    for char in value:
        if char in special_chars:
            escaped.append("\\")
        escaped.append(char)
    return "".join(escaped)


def normalize_artist_search_result(
    payload: dict[str, Any],
) -> MusicBrainzArtistSearchResult:
    """Normalize one MusicBrainz artist search result into a typed object."""
    return MusicBrainzArtistSearchResult(
        mbid=str(payload["id"]),
        name=str(payload["name"]),
        score=_coerce_int(payload.get("score")),
        disambiguation=payload.get("disambiguation"),
        country=payload.get("country"),
        artist_type=payload.get("type"),
        raw_payload=payload,
    )


def format_artist_search_results(
    results: list[MusicBrainzArtistSearchResult],
) -> str:
    """Format artist search results as simple tab-separated lines for CLI output."""
    lines = []
    for result in results:
        extras = []
        if result.score is not None:
            extras.append(f"score={result.score}")
        if result.artist_type:
            extras.append(f"type={result.artist_type}")
        if result.country:
            extras.append(f"country={result.country}")
        if result.disambiguation:
            extras.append(result.disambiguation)

        suffix = f"\t({' | '.join(extras)})" if extras else ""
        lines.append(f"{result.name}\t{result.mbid}{suffix}")
    return "\n".join(lines)


def choose_best_artist_match(
    search_text: str,
    results: list[MusicBrainzArtistSearchResult],
) -> MusicBrainzArtistSearchResult | None:
    """Choose the best search result for a seed artist name."""
    if not results:
        return None

    normalized_search = _normalize_artist_name(search_text)
    exact_matches = [
        result
        for result in results
        if _normalize_artist_name(result.name) == normalized_search
    ]
    candidate_results = exact_matches or results

    return max(
        candidate_results,
        key=lambda result: (
            result.score if result.score is not None else -1,
            -len(result.name),
        ),
    )


def serialize_artist_mbid_mapping(
    artist_name: str,
    result: MusicBrainzArtistSearchResult | None,
) -> dict[str, Any]:
    """Serialize one seed artist mapping row for JSON output."""
    if result is None:
        return {
            "artist_name": artist_name,
            "artist_mbid": None,
            "matched_name": None,
            "score": None,
            "artist_type": None,
            "country": None,
            "disambiguation": None,
            "status": "unmatched",
        }

    return {
        "artist_name": artist_name,
        "artist_mbid": result.mbid,
        "matched_name": result.name,
        "score": result.score,
        "artist_type": result.artist_type,
        "country": result.country,
        "disambiguation": result.disambiguation,
        "status": "matched",
    }


def _coerce_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _normalize_artist_name(value: str) -> str:
    """Normalize artist names for simple exact-match comparison."""
    return " ".join(value.casefold().split())
