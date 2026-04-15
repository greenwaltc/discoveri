from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import unittest
from uuid import UUID

from app import db
from app.types import DISCOVERY_JOB_TYPE
from app.repositories import (
    _deserialize_crawl_job,
    ArtistRepository,
    CrawlQueueRepository,
    FetchRunRepository,
    SimilarityEdgeRepository,
)


class RepositoryIntegrationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = db.create_in_memory_connection()
        self.artist_repository = ArtistRepository(self.connection)
        self.edge_repository = SimilarityEdgeRepository(self.connection)
        self.queue_repository = CrawlQueueRepository(self.connection)
        self.fetch_run_repository = FetchRunRepository(self.connection)

        self.source_artist = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        self.neighbor_one = UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0")
        self.neighbor_two = UUID("6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3")

    def tearDown(self) -> None:
        self.connection.close()

    def test_artist_repository_persists_and_reads_artist(self) -> None:
        self.artist_repository.upsert_artist(
            self.source_artist,
            discovery_depth=2,
            crawl_status="queued",
            priority_score=5.5,
        )
        self.connection.commit()

        artist = self.artist_repository.get_artist(self.source_artist)

        self.assertIsNotNone(artist)
        self.assertEqual(artist["artist_mbid"], str(self.source_artist))
        self.assertEqual(artist["discovery_depth"], 2)
        self.assertEqual(artist["crawl_status"], "queued")
        self.assertEqual(artist["priority_score"], 5.5)

    def test_upsert_artist_keeps_shallowest_discovery_depth(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist, discovery_depth=4)
        self.artist_repository.upsert_artist(self.source_artist, discovery_depth=2)
        self.connection.commit()

        artist = self.artist_repository.get_artist(self.source_artist)

        self.assertEqual(artist["discovery_depth"], 2)

    def test_upsert_artist_merges_metadata_without_erasing_existing_values(self) -> None:
        self.artist_repository.upsert_artist(
            self.source_artist,
            artist_name="Radiohead",
            artist_country="GB",
            metadata_source="musicbrainz",
        )
        self.artist_repository.upsert_artist(
            self.source_artist,
            artist_type="Group",
            artist_disambiguation="English rock band",
            metadata_source="listenbrainz",
        )
        self.connection.commit()

        artist = self.artist_repository.get_artist(self.source_artist)

        self.assertEqual(artist["artist_name"], "Radiohead")
        self.assertEqual(artist["artist_type"], "Group")
        self.assertEqual(artist["artist_country"], "GB")
        self.assertEqual(artist["artist_disambiguation"], "English rock band")
        self.assertEqual(artist["metadata_source"], "listenbrainz")
        self.assertIsNotNone(artist["metadata_updated_at"])

    def test_list_existing_artist_mbids_returns_only_present_artists(self) -> None:
        self.artist_repository.upsert_artists([self.source_artist, self.neighbor_one])
        self.connection.commit()

        existing_artist_mbids = self.artist_repository.list_existing_artist_mbids(
            [self.source_artist, self.neighbor_one, self.neighbor_two]
        )

        self.assertEqual(
            existing_artist_mbids,
            {self.source_artist, self.neighbor_one},
        )

    def test_list_existing_artist_mbids_returns_empty_set_for_empty_input(self) -> None:
        self.assertEqual(self.artist_repository.list_existing_artist_mbids([]), set())

    def test_mark_fetch_succeeded_updates_fetch_metadata(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        self.artist_repository.mark_fetch_succeeded(self.source_artist, changed=True)
        self.connection.commit()

        artist = self.artist_repository.get_artist(self.source_artist)

        self.assertEqual(artist["times_fetched"], 1)
        self.assertEqual(artist["times_changed"], 1)
        self.assertEqual(artist["crawl_status"], "fetched")
        self.assertIsNotNone(artist["last_fetched_at"])
        self.assertIsNotNone(artist["last_change_at"])

    def test_similarity_edge_repository_persists_edges(self) -> None:
        self.artist_repository.upsert_artists(
            [self.source_artist, self.neighbor_one, self.neighbor_two]
        )
        self.edge_repository.upsert_edges(
            self.source_artist,
            [
                {"artist_mbid": self.neighbor_one, "score": 0.91},
                {"artist_mbid": self.neighbor_two, "score": 0.67, "rank": 7},
            ],
        )
        self.connection.commit()

        edges = self.edge_repository.list_edges_for_source(self.source_artist)

        self.assertEqual(len(edges), 2)
        self.assertEqual(edges[0]["target_artist_mbid"], str(self.neighbor_one))
        self.assertEqual(edges[0]["similarity_rank"], 1)
        self.assertEqual(edges[1]["target_artist_mbid"], str(self.neighbor_two))
        self.assertEqual(edges[1]["similarity_rank"], 7)

    def test_mark_edges_missing_increments_misses_and_retires_edge(self) -> None:
        self.artist_repository.upsert_artists(
            [self.source_artist, self.neighbor_one, self.neighbor_two]
        )
        self.edge_repository.upsert_edges(
            self.source_artist,
            [
                {"artist_mbid": self.neighbor_one, "score": 0.91, "rank": 1},
                {"artist_mbid": self.neighbor_two, "score": 0.67, "rank": 2},
            ],
        )
        self.edge_repository.mark_edges_missing(
            self.source_artist,
            [self.neighbor_two],
            retire_after_misses=2,
        )
        self.connection.commit()

        active_edges = self.edge_repository.list_active_edges_for_source(self.source_artist)
        all_edges = self.edge_repository.list_edges_for_source(self.source_artist)

        self.assertEqual(len(active_edges), 2)
        missing_edge = next(
            edge for edge in all_edges if edge["target_artist_mbid"] == str(self.neighbor_two)
        )
        self.assertEqual(missing_edge["consecutive_misses"], 1)
        self.assertEqual(missing_edge["is_active"], 1)

        self.edge_repository.mark_edges_missing(
            self.source_artist,
            [self.neighbor_two],
            retire_after_misses=2,
        )
        self.connection.commit()

        active_edges = self.edge_repository.list_active_edges_for_source(self.source_artist)
        all_edges = self.edge_repository.list_edges_for_source(self.source_artist)
        retired_edge = next(
            edge for edge in all_edges if edge["target_artist_mbid"] == str(self.neighbor_two)
        )

        self.assertEqual(len(active_edges), 1)
        self.assertEqual(retired_edge["consecutive_misses"], 2)
        self.assertEqual(retired_edge["is_active"], 0)

    def test_crawl_queue_repository_persists_and_merges_open_jobs(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=9.0,
            payload={"seed": True},
        )
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=4.0,
            payload={"origin": "manual"},
        )
        self.connection.commit()

        jobs = self.queue_repository.list_jobs_for_artist(self.source_artist)

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["priority"], 9.0)
        self.assertEqual(
            json.loads(jobs[0]["payload"]),
            {"origin": "manual", "seed": True},
        )
        self.assertEqual(
            self.artist_repository.get_artist(self.source_artist)["crawl_status"],
            "queued",
        )

    def test_claim_next_job_transitions_job_to_claimed(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=9.0,
            payload={"seed": True},
        )

        claimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )

        self.assertIsNotNone(claimed_job)
        self.assertEqual(claimed_job.status, "claimed")
        self.assertEqual(claimed_job.worker_id, "worker-a")
        self.assertEqual(claimed_job.attempts, 1)
        self.assertEqual(claimed_job.payload, {"seed": True})

    def test_claim_next_job_returns_none_when_queue_is_empty(self) -> None:
        claimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )

        self.assertIsNone(claimed_job)

    def test_claim_next_job_prefers_highest_priority_due_job(self) -> None:
        self.artist_repository.upsert_artists([self.source_artist, self.neighbor_one])
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=1.0,
        )
        self.queue_repository.enqueue_artist(
            self.neighbor_one,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=10.0,
        )

        claimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )

        self.assertIsNotNone(claimed_job)
        self.assertEqual(claimed_job.artist_mbid, self.neighbor_one)

    def test_claim_next_job_can_reclaim_stale_claimed_job(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        stale_run_after = datetime.now(UTC) - timedelta(minutes=20)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=3.0,
            run_after=stale_run_after,
        )
        claimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )

        self.assertIsNotNone(claimed_job)

        with db.transaction(self.connection):
            self.connection.execute(
                """
                UPDATE crawl_queue
                SET claimed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                ("2000-01-01 00:00:00", "2000-01-01 00:00:00", claimed_job.id),
            )

        reclaimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-b",
            claim_timeout_seconds=1.0,
        )

        self.assertIsNotNone(reclaimed_job)
        self.assertEqual(reclaimed_job.id, claimed_job.id)
        self.assertEqual(reclaimed_job.worker_id, "worker-b")
        self.assertEqual(reclaimed_job.attempts, 2)

    def test_mark_job_completed_and_failed_update_terminal_state(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=2.0,
        )
        claimed_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )

        self.queue_repository.mark_job_completed(claimed_job.id)
        self.connection.commit()
        completed_job = self.queue_repository.get_job(claimed_job.id)

        self.assertEqual(completed_job["status"], "completed")
        self.assertIsNotNone(completed_job["finished_at"])

        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=2.0,
        )
        claimed_refresh_job = self.queue_repository.claim_next_job(
            worker_id="worker-a",
            claim_timeout_seconds=300.0,
        )
        self.queue_repository.mark_job_failed(
            claimed_refresh_job.id,
            error_message="boom",
        )
        self.connection.commit()
        failed_job = self.queue_repository.get_job(claimed_refresh_job.id)

        self.assertEqual(failed_job["status"], "failed")
        self.assertEqual(failed_job["last_error"], "boom")

    def test_deserialize_crawl_job_handles_none_and_dict_payloads(self) -> None:
        self.assertIsNone(_deserialize_crawl_job(None))

        record = _deserialize_crawl_job(
            {
                "id": 1,
                "artist_mbid": str(self.source_artist),
                "job_type": DISCOVERY_JOB_TYPE.EXPLORATION,
                "priority": 2.0,
                "status": "pending",
                "attempts": 0,
                "run_after": "2026-01-01 00:00:00",
                "claimed_at": None,
                "finished_at": None,
                "worker_id": None,
                "last_error": None,
                "payload": {"seed": True},
            }
        )

        self.assertEqual(record.id, 1)
        self.assertEqual(record.payload, {"seed": True})

    def test_fetch_run_repository_persists_start_and_finish(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist)
        run_id = self.fetch_run_repository.start_run(self.source_artist)
        self.fetch_run_repository.finish_run(
            run_id,
            status="succeeded",
            neighbor_count=12,
            http_status=200,
            response_fingerprint="abc123",
        )
        self.connection.commit()

        run = self.fetch_run_repository.get_run(run_id)

        self.assertIsNotNone(run)
        self.assertEqual(run["artist_mbid"], str(self.source_artist))
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual(run["neighbor_count"], 12)
        self.assertEqual(run["http_status"], 200)
        self.assertEqual(run["response_fingerprint"], "abc123")
        self.assertIsNotNone(run["finished_at"])

    def test_crawl_queue_repository_respects_pending_limit(self) -> None:
        import os
        import app.config as config

        # Set limit to 2
        old_limit = os.environ.get('CRAWL_QUEUE_PENDING_LIMIT')
        os.environ['CRAWL_QUEUE_PENDING_LIMIT'] = '2'
        config.get_settings.cache_clear()

        try:
            # Upsert artists
            self.artist_repository.upsert_artist(self.source_artist)
            self.artist_repository.upsert_artist(self.neighbor_one)
            self.artist_repository.upsert_artist(self.neighbor_two)

            # Enqueue first two jobs
            self.queue_repository.enqueue_artist(
                self.source_artist,
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=1.0,
            )
            self.queue_repository.enqueue_artist(
                self.neighbor_one,
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=1.0,
            )
            self.connection.commit()

            # Verify 2 pending jobs
            with db.open_cursor(self.connection) as cursor:
                cursor.execute("SELECT COUNT(*) FROM crawl_queue WHERE status = 'pending'")
                self.assertEqual(cursor.fetchone()[0], 2)

            # Try to enqueue third job, should be rejected
            self.queue_repository.enqueue_artist(
                self.neighbor_two,
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=1.0,
            )
            self.connection.commit()

            # Still 2 pending jobs
            with db.open_cursor(self.connection) as cursor:
                cursor.execute("SELECT COUNT(*) FROM crawl_queue WHERE status = 'pending'")
                self.assertEqual(cursor.fetchone()[0], 2)

            # Verify the third artist was not queued
            jobs = self.queue_repository.list_jobs_for_artist(self.neighbor_two)
            self.assertEqual(len(jobs), 0)
        finally:
            if old_limit is not None:
                os.environ["CRAWL_QUEUE_PENDING_LIMIT"] = old_limit
            else:
                os.environ.pop("CRAWL_QUEUE_PENDING_LIMIT", None)
            config.get_settings.cache_clear()

    def test_crawl_queue_enqueue_artists_respects_pending_limit_across_batch(self) -> None:
        import os

        import app.config as config

        third = UUID("aaaaaaaa-bbbb-4ccc-bddd-eeeeeeeeeeee")

        old_limit = os.environ.get("CRAWL_QUEUE_PENDING_LIMIT")
        os.environ["CRAWL_QUEUE_PENDING_LIMIT"] = "2"
        config.get_settings.cache_clear()

        try:
            self.artist_repository.upsert_artists(
                [self.source_artist, self.neighbor_one, self.neighbor_two, third]
            )
            enqueued = self.queue_repository.enqueue_artists(
                [
                    (self.neighbor_one, {"i": 1}),
                    (self.neighbor_two, {"i": 2}),
                    (third, {"i": 3}),
                ],
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=1.0,
            )
            self.connection.commit()

            self.assertEqual(enqueued, (self.neighbor_one, self.neighbor_two))
            with db.open_cursor(self.connection) as cursor:
                cursor.execute(
                    "SELECT COUNT(*) AS c FROM crawl_queue WHERE status = 'pending'"
                )
                self.assertEqual(cursor.fetchone()["c"], 2)
            self.assertEqual(len(self.queue_repository.list_jobs_for_artist(third)), 0)
        finally:
            if old_limit is not None:
                os.environ["CRAWL_QUEUE_PENDING_LIMIT"] = old_limit
            else:
                os.environ.pop("CRAWL_QUEUE_PENDING_LIMIT", None)
            config.get_settings.cache_clear()

    def test_crawl_queue_enqueue_artists_empty_is_noop(self) -> None:
        self.assertEqual(
            self.queue_repository.enqueue_artists(
                [],
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=1.0,
            ),
            (),
        )
