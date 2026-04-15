from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID

from app import db
from app.models import SimilarArtist, SimilarArtistsResponse
from app.reconcile import (
    DEFAULT_DISCOVERY_PRIORITY,
    EdgeClassification,
    _is_edge_active,
    _resolve_source_depth,
    classify_similarity_edges,
    prepare_neighbors_for_reconciliation,
    reconcile_similar_artists_response,
)
from app.repositories import ArtistRepository, SimilarityEdgeRepository
from app.types import DISCOVERY_JOB_TYPE


SOURCE_ARTIST_MBID = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
NEIGHBOR_ONE_MBID = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
NEIGHBOR_TWO_MBID = UUID("6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3")
NEIGHBOR_THREE_MBID = UUID("5fd3e72d-5c24-4482-8ba6-ccdf8036f2fa")


def make_response(
    *,
    neighbors: list[SimilarArtist],
) -> SimilarArtistsResponse:
    return SimilarArtistsResponse(
        artist_mbid=SOURCE_ARTIST_MBID,
        fetched_at=datetime.now(UTC),
        similar_artists=neighbors,
        raw_payload=[
            {
                "artist_mbid": str(neighbor.artist_mbid),
                "score": neighbor.score,
                "rank": neighbor.rank,
            }
            for neighbor in neighbors
        ],
    )


@contextmanager
def passthrough_transaction(connection):
    yield connection


class ReconciliationPureTestCase(unittest.TestCase):
    def test_prepare_neighbors_for_reconciliation_deduplicates_and_skips_self_edges(
        self,
    ) -> None:
        neighbors = prepare_neighbors_for_reconciliation(
            SOURCE_ARTIST_MBID,
            [
                SimilarArtist(artist_mbid=SOURCE_ARTIST_MBID, score=1.0, rank=1),
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.9, rank=2),
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.7, rank=8),
                SimilarArtist(artist_mbid=NEIGHBOR_TWO_MBID, score=0.5, rank=None),
            ],
        )

        self.assertEqual(
            neighbors,
            [
                {
                    "artist_mbid": NEIGHBOR_ONE_MBID,
                    "score": 0.9,
                    "rank": 2,
                    "artist_name": None,
                },
                {
                    "artist_mbid": NEIGHBOR_TWO_MBID,
                    "score": 0.5,
                    "rank": 4,
                    "artist_name": None,
                },
            ],
        )

    def test_classify_similarity_edges_splits_edge_states(self) -> None:
        classification = classify_similarity_edges(
            [
                {
                    "target_artist_mbid": str(NEIGHBOR_ONE_MBID),
                    "similarity_score": 0.9,
                    "similarity_rank": 1,
                },
                {
                    "target_artist_mbid": str(NEIGHBOR_TWO_MBID),
                    "similarity_score": 0.7,
                    "similarity_rank": 2,
                },
            ],
            [
                {"artist_mbid": NEIGHBOR_ONE_MBID, "score": 0.9, "rank": 1},
                {"artist_mbid": NEIGHBOR_TWO_MBID, "score": 0.8, "rank": 2},
                {"artist_mbid": NEIGHBOR_THREE_MBID, "score": 0.6, "rank": 3},
            ],
        )

        self.assertEqual(
            classification,
            EdgeClassification(
                new_edge_mbids=(NEIGHBOR_THREE_MBID,),
                unchanged_edge_mbids=(NEIGHBOR_ONE_MBID,),
                changed_edge_mbids=(NEIGHBOR_TWO_MBID,),
                missing_edge_mbids=(),
            ),
        )

    def test_private_helpers_cover_remaining_source_depth_and_active_edge_cases(self) -> None:
        self.assertIsNone(_resolve_source_depth({"discovery_depth": None}, None))
        self.assertEqual(_resolve_source_depth({"discovery_depth": 5}, None), 5)
        self.assertTrue(_is_edge_active({"is_active": True}))


class ReconciliationMockedTestCase(unittest.TestCase):
    def test_reconcile_similar_artists_response_coordinates_repositories(self) -> None:
        connection = MagicMock()
        artist_repository = MagicMock()
        edge_repository = MagicMock()
        queue_repository = MagicMock()
        fetch_run_repository = MagicMock()

        artist_repository.get_artist.return_value = {"discovery_depth": 4}
        artist_repository.list_existing_artist_mbids.return_value = {NEIGHBOR_ONE_MBID}
        edge_repository.list_active_edges_for_source.return_value = [
            {
                "target_artist_mbid": str(NEIGHBOR_ONE_MBID),
                "similarity_score": 0.9,
                "similarity_rank": 1,
            }
        ]
        edge_repository.list_edges_for_source.return_value = [
            {
                "target_artist_mbid": str(NEIGHBOR_ONE_MBID),
                "similarity_score": 0.9,
                "similarity_rank": 1,
                "is_active": True,
            },
            {
                "target_artist_mbid": str(NEIGHBOR_TWO_MBID),
                "similarity_score": 0.7,
                "similarity_rank": 2,
                "is_active": False,
            },
        ]
        fetch_run_repository.start_run.return_value = 41
        queue_repository.enqueue_artists.return_value = (NEIGHBOR_THREE_MBID,)

        response = make_response(
            neighbors=[
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.9, rank=1),
                SimilarArtist(artist_mbid=NEIGHBOR_THREE_MBID, score=0.4, rank=2),
            ]
        )

        with (
            patch("app.reconcile.ArtistRepository", return_value=artist_repository),
            patch("app.reconcile.SimilarityEdgeRepository", return_value=edge_repository),
            patch("app.reconcile.CrawlQueueRepository", return_value=queue_repository),
            patch("app.reconcile.FetchRunRepository", return_value=fetch_run_repository),
            patch("app.reconcile.db.transaction", side_effect=lambda _: passthrough_transaction(connection)),
            patch("app.reconcile.fingerprint_response", return_value="fp-123"),
        ):
            result = reconcile_similar_artists_response(
                connection,
                response,
                source_discovery_depth=2,
                retire_after_misses=2,
            )

        artist_repository.upsert_artist.assert_called_once_with(
            SOURCE_ARTIST_MBID,
            discovery_depth=2,
            crawl_status="queued",
        )
        artist_repository.upsert_artists.assert_called_once()
        edge_repository.upsert_edges.assert_called_once()
        edge_repository.mark_edges_missing.assert_called_once_with(
            SOURCE_ARTIST_MBID,
            (),
            retire_after_misses=2,
        )
        queue_repository.enqueue_artists.assert_called_once_with(
            [
                (
                    NEIGHBOR_THREE_MBID,
                    {
                        "discovered_from": str(SOURCE_ARTIST_MBID),
                        "discovery_depth": 3,
                    },
                )
            ],
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=DEFAULT_DISCOVERY_PRIORITY,
        )
        fetch_run_repository.start_run.assert_called_once_with(SOURCE_ARTIST_MBID)
        fetch_run_repository.finish_run.assert_called_once_with(
            41,
            status="succeeded",
            neighbor_count=2,
            http_status=200,
            response_fingerprint="fp-123",
        )
        self.assertEqual(result.fetch_run_id, 41)
        self.assertEqual(result.unchanged_edge_mbids, (NEIGHBOR_ONE_MBID,))
        self.assertEqual(result.new_edge_mbids, (NEIGHBOR_THREE_MBID,))
        self.assertEqual(result.discovered_artist_mbids, (NEIGHBOR_THREE_MBID,))
        self.assertEqual(result.enqueued_artist_mbids, (NEIGHBOR_THREE_MBID,))
        self.assertTrue(result.source_artist_changed)

    def test_reconcile_similar_artists_response_respects_provided_fetch_run_id_and_skip_queueing(
        self,
    ) -> None:
        connection = MagicMock()
        artist_repository = MagicMock()
        edge_repository = MagicMock()
        queue_repository = MagicMock()
        fetch_run_repository = MagicMock()

        artist_repository.get_artist.return_value = {"discovery_depth": None}
        artist_repository.list_existing_artist_mbids.return_value = set()
        edge_repository.list_active_edges_for_source.return_value = []
        edge_repository.list_edges_for_source.return_value = []

        response = make_response(
            neighbors=[
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.9, rank=1),
            ]
        )

        with (
            patch("app.reconcile.ArtistRepository", return_value=artist_repository),
            patch("app.reconcile.SimilarityEdgeRepository", return_value=edge_repository),
            patch("app.reconcile.CrawlQueueRepository", return_value=queue_repository),
            patch("app.reconcile.FetchRunRepository", return_value=fetch_run_repository),
            patch("app.reconcile.db.transaction", side_effect=lambda _: passthrough_transaction(connection)),
            patch("app.reconcile.fingerprint_response", return_value="fp-999"),
        ):
            result = reconcile_similar_artists_response(
                connection,
                response,
                source_discovery_depth=None,
                enqueue_discovered_artists=False,
                fetch_run_id=99,
            )

        fetch_run_repository.start_run.assert_not_called()
        queue_repository.enqueue_artists.assert_not_called()
        fetch_run_repository.finish_run.assert_called_once_with(
            99,
            status="succeeded",
            neighbor_count=1,
            http_status=200,
            response_fingerprint="fp-999",
        )
        artist_repository.upsert_artist.assert_called_once_with(
            SOURCE_ARTIST_MBID,
            discovery_depth=None,
            crawl_status="queued",
        )
        self.assertEqual(result.fetch_run_id, 99)
        self.assertEqual(result.enqueued_artist_mbids, ())


class ReconciliationIntegrationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = db.create_in_memory_connection()
        self.artist_repository = ArtistRepository(self.connection)
        self.edge_repository = SimilarityEdgeRepository(self.connection)

    def tearDown(self) -> None:
        self.connection.close()

    def test_reconcile_similar_artists_response_persists_graph_and_queue_state(
        self,
    ) -> None:
        response = make_response(
            neighbors=[
                SimilarArtist(
                    artist_mbid=NEIGHBOR_ONE_MBID,
                    artist_name="Neighbor One",
                    score=0.9,
                    rank=1,
                ),
                SimilarArtist(
                    artist_mbid=NEIGHBOR_TWO_MBID,
                    artist_name="Neighbor Two",
                    score=0.7,
                    rank=2,
                ),
            ]
        )

        result = reconcile_similar_artists_response(
            self.connection,
            response,
            source_discovery_depth=0,
        )

        source_artist = self.artist_repository.get_artist(SOURCE_ARTIST_MBID)
        neighbor_one_artist = self.artist_repository.get_artist(NEIGHBOR_ONE_MBID)
        edges = self.edge_repository.list_edges_for_source(SOURCE_ARTIST_MBID)

        self.assertEqual(result.neighbor_count, 2)
        self.assertEqual(result.discovered_artist_mbids, (NEIGHBOR_ONE_MBID, NEIGHBOR_TWO_MBID))
        self.assertEqual(result.enqueued_artist_mbids, (NEIGHBOR_ONE_MBID, NEIGHBOR_TWO_MBID))
        self.assertEqual(result.new_edge_mbids, (NEIGHBOR_ONE_MBID, NEIGHBOR_TWO_MBID))
        self.assertEqual(source_artist["times_fetched"], 1)
        self.assertEqual(source_artist["times_changed"], 1)
        self.assertEqual(source_artist["discovery_depth"], 0)
        self.assertEqual(neighbor_one_artist["artist_name"], "Neighbor One")
        self.assertEqual(neighbor_one_artist["metadata_source"], "listenbrainz")
        self.assertIsNotNone(neighbor_one_artist["metadata_updated_at"])
        self.assertEqual(edges[0]["similarity_rank"], 1)
        self.assertEqual(edges[1]["similarity_rank"], 2)

        with db.open_cursor(self.connection) as cursor:
            cursor.execute("SELECT COUNT(*) AS job_count FROM crawl_queue")
            job_count = int(cursor.fetchone()["job_count"])
            cursor.execute("SELECT * FROM artist_fetch_runs WHERE id = ?", (result.fetch_run_id,))
            fetch_run = dict(cursor.fetchone())

        self.assertEqual(job_count, 2)
        self.assertEqual(fetch_run["status"], "succeeded")
        self.assertEqual(fetch_run["neighbor_count"], 2)
        self.assertEqual(fetch_run["http_status"], 200)

    def test_reconcile_similar_artists_response_classifies_updates_and_soft_retires_missing_edges(
        self,
    ) -> None:
        first_response = make_response(
            neighbors=[
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.9, rank=1),
                SimilarArtist(artist_mbid=NEIGHBOR_TWO_MBID, score=0.7, rank=2),
            ]
        )
        second_response = make_response(
            neighbors=[
                SimilarArtist(artist_mbid=NEIGHBOR_ONE_MBID, score=0.85, rank=1),
            ]
        )

        reconcile_similar_artists_response(
            self.connection,
            first_response,
            source_discovery_depth=0,
        )
        second_result = reconcile_similar_artists_response(
            self.connection,
            second_response,
            source_discovery_depth=0,
            retire_after_misses=2,
        )

        edges_after_second_fetch = self.edge_repository.list_edges_for_source(
            SOURCE_ARTIST_MBID
        )
        missing_edge = next(
            edge
            for edge in edges_after_second_fetch
            if edge["target_artist_mbid"] == str(NEIGHBOR_TWO_MBID)
        )
        changed_edge = next(
            edge
            for edge in edges_after_second_fetch
            if edge["target_artist_mbid"] == str(NEIGHBOR_ONE_MBID)
        )

        self.assertEqual(second_result.changed_edge_mbids, (NEIGHBOR_ONE_MBID,))
        self.assertEqual(second_result.missing_edge_mbids, (NEIGHBOR_TWO_MBID,))
        self.assertEqual(second_result.retired_edge_mbids, ())
        self.assertTrue(second_result.source_artist_changed)
        self.assertEqual(changed_edge["similarity_score"], 0.85)
        self.assertEqual(missing_edge["consecutive_misses"], 1)
        self.assertEqual(missing_edge["is_active"], 1)

        third_result = reconcile_similar_artists_response(
            self.connection,
            second_response,
            source_discovery_depth=0,
            retire_after_misses=2,
        )
        edges_after_third_fetch = self.edge_repository.list_edges_for_source(
            SOURCE_ARTIST_MBID
        )
        retired_edge = next(
            edge
            for edge in edges_after_third_fetch
            if edge["target_artist_mbid"] == str(NEIGHBOR_TWO_MBID)
        )
        source_artist = self.artist_repository.get_artist(SOURCE_ARTIST_MBID)

        self.assertEqual(third_result.unchanged_edge_mbids, (NEIGHBOR_ONE_MBID,))
        self.assertEqual(third_result.missing_edge_mbids, (NEIGHBOR_TWO_MBID,))
        self.assertEqual(third_result.retired_edge_mbids, (NEIGHBOR_TWO_MBID,))
        self.assertTrue(third_result.source_artist_changed)
        self.assertEqual(retired_edge["consecutive_misses"], 2)
        self.assertEqual(retired_edge["is_active"], 0)
        self.assertEqual(source_artist["times_fetched"], 3)
        self.assertEqual(source_artist["times_changed"], 3)
