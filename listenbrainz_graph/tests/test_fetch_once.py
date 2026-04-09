from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from uuid import UUID

from app.fetch_once import (
    DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
    fetch_once_json,
    fetch_once_payload,
    fetch_once_with_in_memory_persistence,
    fetch_once_with_in_memory_persistence_json,
)
from app.models import SimilarArtist, SimilarArtistsResponse


class FakeClient:
    def fetch_similar_artists(self, artist_mbid: UUID) -> SimilarArtistsResponse:
        return SimilarArtistsResponse(
            artist_mbid=artist_mbid,
            fetched_at=datetime.now(UTC),
            similar_artists=[
                SimilarArtist(
                    artist_mbid=UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0"),
                    artist_name="Similar Artist",
                    score=0.87,
                    rank=1,
                ),
                SimilarArtist(
                    artist_mbid=UUID("6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3"),
                    artist_name="Second Artist",
                    score=0.66,
                    rank=2,
                ),
            ],
            raw_payload=[
                {"artist_mbid": "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0", "score": 0.87},
                {"artist_mbid": "6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3", "score": 0.66},
            ],
        )


class FetchOnceTestCase(unittest.TestCase):
    def test_fetch_once_payload_returns_serializable_rows(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")

        payload = fetch_once_payload(FakeClient(), artist_mbid, max_neighbors=1)

        self.assertEqual(
            payload,
            [
                {
                    "artist_mbid": "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
                    "artist_name": "Similar Artist",
                    "score": 0.87,
                    "rank": 1,
                }
            ],
        )

    def test_fetch_once_json_returns_pretty_json(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")

        output = fetch_once_json(FakeClient(), artist_mbid, max_neighbors=1)

        self.assertEqual(
            json.loads(output),
            [
                {
                    "artist_mbid": "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
                    "artist_name": "Similar Artist",
                    "score": 0.87,
                    "rank": 1,
                }
            ],
        )

    def test_fetch_once_with_in_memory_persistence_round_trips_data(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")

        output = fetch_once_with_in_memory_persistence(
            FakeClient(),
            artist_mbid,
            max_neighbors=1,
        )

        self.assertEqual(
            output["fetched_neighbors"],
            [
                {
                    "artist_mbid": "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
                    "artist_name": "Similar Artist",
                    "score": 0.87,
                    "rank": 1,
                }
            ],
        )
        self.assertEqual(output["in_memory_verification"]["artist_count"], 2)
        self.assertEqual(output["in_memory_verification"]["edge_count"], 1)
        self.assertEqual(output["in_memory_verification"]["queue_count"], 1)
        self.assertEqual(
            output["in_memory_verification"]["source_artist"]["artist_mbid"],
            str(artist_mbid),
        )
        self.assertEqual(
            output["in_memory_verification"]["stored_edges"][0]["target_artist_mbid"],
            "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
        )
        self.assertEqual(
            output["in_memory_verification"]["queue_jobs"][0]["artist_mbid"],
            "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
        )
        self.assertEqual(
            output["in_memory_verification"]["fetch_run"]["neighbor_count"],
            1,
        )
        self.assertEqual(
            output["in_memory_verification"]["reconciliation"]["new_edge_mbids"],
            ["2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0"],
        )

    def test_default_fetch_once_neighbor_limit_is_25(self) -> None:
        self.assertEqual(DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT, 25)

    def test_fetch_once_with_in_memory_persistence_json_returns_json_string(self) -> None:
        artist_mbid = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")

        output = fetch_once_with_in_memory_persistence_json(
            FakeClient(),
            artist_mbid,
            max_neighbors=1,
        )

        parsed = json.loads(output)
        self.assertEqual(parsed["in_memory_verification"]["edge_count"], 1)
