from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import ANY, MagicMock, patch
from uuid import UUID

import requests

from app import db
from app.api import ListenBrainzAPIError
from app.config import Settings
from app.models import CrawlJobRecord, SimilarArtist, SimilarArtistsResponse
from app.repositories import ArtistRepository, CrawlQueueRepository
from app.types import DISCOVERY_JOB_TYPE
from app.logging_config import reset_logging_configuration_for_tests
from app.worker import (
    CrawlWorker,
    WorkerIterationResult,
    _extract_http_status,
    _status_for_exception,
)


def make_settings() -> Settings:
    return Settings(
        app_env="test",
        log_level="DEBUG",
        log_file=Path(tempfile.gettempdir()) / "listenbrainz_graph_worker_test.log",
        log_format="text",
        database_backend="sqlite_memory",
        listenbrainz_base_url="https://example.test",
        request_timeout_seconds=5.0,
        request_max_retries=2,
        request_backoff_seconds=0.1,
        request_min_interval_seconds=0.0,
        worker_id="test-worker",
        poll_interval_seconds=1.0,
        queue_claim_timeout_seconds=300.0,
        refresh_interval_seconds=3600.0,
        refresh_job_priority=0.5,
        crawl_queue_pending_limit=10000,
        db_host="db.example",
        db_port=5432,
        db_name="listenbrainz_graph",
        db_user="tester",
        db_password="secret",
        db_sslmode="disable",
    )


def make_response(artist_mbid: UUID) -> SimilarArtistsResponse:
    return SimilarArtistsResponse(
        artist_mbid=artist_mbid,
        fetched_at=datetime.now(UTC),
        similar_artists=[
            SimilarArtist(
                artist_mbid=UUID("2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0"),
                artist_name="Neighbor One",
                score=0.9,
                rank=1,
            ),
            SimilarArtist(
                artist_mbid=UUID("6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3"),
                artist_name="Neighbor Two",
                score=0.7,
                rank=2,
            ),
        ],
        raw_payload=[
            {
                "artist_mbid": "2c3e3f1c-b0f3-4f21-a816-bfc5d84e0af0",
                "score": 0.9,
                "rank": 1,
            },
            {
                "artist_mbid": "6ef77067-6f9f-4c19-a3ff-87ee0f5fc7f3",
                "score": 0.7,
                "rank": 2,
            },
        ],
    )


@contextmanager
def passthrough_transaction(connection):
    yield connection


class CrawlWorkerMockedTestCase(unittest.TestCase):
    def test_run_once_returns_idle_when_no_due_job_exists(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        worker = CrawlWorker(connection, settings=settings, api_client=MagicMock())
        worker.queue_repository = MagicMock()
        worker.queue_repository.claim_next_job.return_value = None

        result = worker.run_once()

        self.assertEqual(result.status, "idle")

    def test_run_once_claims_and_processes_successful_job(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        api_client = MagicMock()
        api_client.fetch_similar_artists.return_value = make_response(
            UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")
        )
        worker = CrawlWorker(connection, settings=settings, api_client=api_client)
        worker.queue_repository = MagicMock()
        worker.fetch_run_repository = MagicMock()
        worker.artist_repository = MagicMock()

        job = CrawlJobRecord(
            id=11,
            artist_mbid=UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9"),
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=5.0,
            status="claimed",
            attempts=1,
            payload={"discovery_depth": 0},
        )
        worker.queue_repository.claim_next_job.return_value = job
        worker.fetch_run_repository.start_run.return_value = 41

        with (
            patch("app.worker.db.transaction", side_effect=lambda _: passthrough_transaction(connection)),
            patch("app.worker.reconcile_similar_artists_response") as reconcile_mock,
        ):
            reconcile_mock.return_value = MagicMock()
            result = worker.run_once()

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.job_id, 11)
        worker.queue_repository.claim_next_job.assert_called_once_with(
            worker_id="test-worker",
            claim_timeout_seconds=300.0,
        )
        worker.fetch_run_repository.start_run.assert_called_once_with(job.artist_mbid)
        api_client.fetch_similar_artists.assert_called_once_with(job.artist_mbid)
        reconcile_mock.assert_called_once()
        worker.queue_repository.mark_job_completed.assert_called_once_with(11)
        worker.queue_repository.enqueue_artist.assert_called_once_with(
            job.artist_mbid,
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=0.5,
            run_after=ANY,
            payload={"scheduled_by": "test-worker", "source_job_id": 11},
        )

    def test_process_job_marks_failure_and_fetch_run_metadata(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        api_client = MagicMock()
        api_client.fetch_similar_artists.side_effect = requests.Timeout("too slow")
        worker = CrawlWorker(connection, settings=settings, api_client=api_client)
        worker.fetch_run_repository = MagicMock()
        worker.queue_repository = MagicMock()
        worker.artist_repository = MagicMock()
        worker.fetch_run_repository.start_run.return_value = 99

        job = CrawlJobRecord(
            id=22,
            artist_mbid=UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9"),
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=1.0,
            status="claimed",
            attempts=3,
            payload={},
        )

        with patch(
            "app.worker.db.transaction",
            side_effect=lambda _: passthrough_transaction(connection),
        ):
            result = worker.process_job(job)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.fetch_run_id, 99)
        worker.fetch_run_repository.finish_run.assert_called_once_with(
            99,
            status="timeout",
            error_message="too slow",
            http_status=None,
        )
        worker.queue_repository.mark_job_failed.assert_called_once_with(
            22,
            error_message="too slow",
        )
        worker.artist_repository.mark_fetch_failed.assert_called_once_with(
            job.artist_mbid
        )

    def test_run_forever_sleeps_when_idle(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        sleep_mock = MagicMock(side_effect=RuntimeError("stop"))
        worker = CrawlWorker(
            connection,
            settings=settings,
            api_client=MagicMock(),
            sleep_fn=sleep_mock,
        )

        with patch.object(
            worker,
            "run_once",
            side_effect=[WorkerIterationResult(status="idle"), RuntimeError("done")],
        ):
            with self.assertRaises(RuntimeError):
                worker.run_forever()

        sleep_mock.assert_called_once_with(1.0)

    def test_run_forever_continues_after_completed_iteration(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        worker = CrawlWorker(
            connection,
            settings=settings,
            api_client=MagicMock(),
            sleep_fn=lambda _: None,
        )

        with patch.object(
            worker,
            "run_once",
            side_effect=[
                WorkerIterationResult(status="completed"),
                RuntimeError("done"),
            ],
        ):
            with self.assertRaises(RuntimeError):
                worker.run_forever()

    def test_worker_helper_methods_cover_remaining_branches(self) -> None:
        connection = MagicMock()
        worker = CrawlWorker(connection, settings=make_settings(), api_client=MagicMock())

        exploration_job = CrawlJobRecord(
            id=1,
            artist_mbid=UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9"),
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=1.0,
            status="claimed",
            attempts=1,
            payload={},
        )
        refresh_job = CrawlJobRecord(
            id=2,
            artist_mbid=UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9"),
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=1.0,
            status="claimed",
            attempts=1,
            payload={},
        )

        self.assertEqual(worker._resolve_source_discovery_depth(exploration_job), 0)
        self.assertIsNone(worker._resolve_source_discovery_depth(refresh_job))
        self.assertEqual(_status_for_exception(RuntimeError("boom")), "failed")

        http_error = requests.HTTPError("gone")
        http_error.response = MagicMock(status_code=410)
        self.assertEqual(_extract_http_status(http_error), 410)

        nested_http_error = requests.HTTPError("bad gateway")
        nested_http_error.response = MagicMock(status_code=502)
        listenbrainz_error = ListenBrainzAPIError("fetch failed")
        listenbrainz_error.__cause__ = nested_http_error
        self.assertEqual(_extract_http_status(listenbrainz_error), 502)


class FakeSuccessAPIClient:
    def fetch_similar_artists(self, artist_mbid: UUID) -> SimilarArtistsResponse:
        return make_response(artist_mbid)


class FakeFailureAPIClient:
    def fetch_similar_artists(self, artist_mbid: UUID) -> SimilarArtistsResponse:
        timeout = requests.Timeout("network timeout")
        raise ListenBrainzAPIError("Failed to fetch similar artists") from timeout


class CrawlWorkerIntegrationTestCase(unittest.TestCase):
    def setUp(self) -> None:
        reset_logging_configuration_for_tests()
        self.connection = db.create_in_memory_connection()
        self.settings = make_settings()
        self.artist_repository = ArtistRepository(self.connection)
        self.queue_repository = CrawlQueueRepository(self.connection)
        self.source_artist = UUID("4d5447d7-c61c-4120-ba1b-d7f471d385b9")

    def tearDown(self) -> None:
        self.connection.close()

    def test_run_once_processes_claimed_job_and_schedules_refresh(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist, discovery_depth=0)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
            priority=9.0,
            payload={"discovery_depth": 0},
        )
        self.connection.commit()

        worker = CrawlWorker(
            self.connection,
            settings=self.settings,
            api_client=FakeSuccessAPIClient(),
            sleep_fn=lambda _: None,
        )

        result = worker.run_once()

        self.assertEqual(result.status, "completed")
        self.assertIsNotNone(result.reconciliation_result)

        exploration_jobs = [
            job
            for job in self.queue_repository.list_jobs_for_artist(self.source_artist)
            if job["job_type"] == DISCOVERY_JOB_TYPE.EXPLORATION
        ]
        refresh_jobs = [
            job
            for job in self.queue_repository.list_jobs_for_artist(self.source_artist)
            if job["job_type"] == DISCOVERY_JOB_TYPE.REFRESH
        ]

        self.assertEqual(exploration_jobs[0]["status"], "completed")
        self.assertEqual(len(refresh_jobs), 1)
        self.assertEqual(refresh_jobs[0]["status"], "pending")

        with db.open_cursor(self.connection) as cursor:
            cursor.execute(
                """
                SELECT COUNT(*) AS edge_count
                FROM artist_similarity_edges
                WHERE source_artist_mbid = ?
                """,
                (str(self.source_artist),),
            )
            edge_count = int(cursor.fetchone()["edge_count"])
            cursor.execute(
                "SELECT COUNT(*) AS run_count FROM artist_fetch_runs WHERE artist_mbid = ?",
                (str(self.source_artist),),
            )
            run_count = int(cursor.fetchone()["run_count"])
            cursor.execute(
                """
                SELECT COUNT(*) AS pending_exploration_count
                FROM crawl_queue
                WHERE job_type = 'exploration' AND status = 'pending'
                """
            )
            pending_exploration_count = int(
                cursor.fetchone()["pending_exploration_count"]
            )

        self.assertEqual(edge_count, 2)
        self.assertEqual(run_count, 1)
        self.assertEqual(pending_exploration_count, 2)

    def test_run_once_marks_job_failed_when_fetch_fails(self) -> None:
        self.artist_repository.upsert_artist(self.source_artist, discovery_depth=0)
        self.queue_repository.enqueue_artist(
            self.source_artist,
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=4.0,
        )
        self.connection.commit()

        worker = CrawlWorker(
            self.connection,
            settings=self.settings,
            api_client=FakeFailureAPIClient(),
            sleep_fn=lambda _: None,
        )

        result = worker.run_once()

        self.assertEqual(result.status, "failed")

        jobs = self.queue_repository.list_jobs_for_artist(self.source_artist)
        self.assertEqual(jobs[0]["status"], "failed")
        self.assertEqual(jobs[0]["last_error"], "Failed to fetch similar artists")
        self.assertEqual(
            self.artist_repository.get_artist(self.source_artist)["crawl_status"],
            "error",
        )

        with db.open_cursor(self.connection) as cursor:
            cursor.execute(
                """
                SELECT status, error_message
                FROM artist_fetch_runs
                WHERE artist_mbid = ?
                ORDER BY id ASC
                """,
                (str(self.source_artist),),
            )
            run = dict(cursor.fetchone())

        self.assertEqual(run["status"], "timeout")
        self.assertEqual(run["error_message"], "Failed to fetch similar artists")
