from __future__ import annotations

from contextlib import contextmanager
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.repositories import (
    ArtistRepository,
    CrawlQueueRepository,
    FetchRunRepository,
    SimilarityEdgeRepository,
)
from app.types import DISCOVERY_JOB_TYPE


@contextmanager
def cursor_context(cursor: MagicMock):
    yield cursor


class PostgresRepositoryBranchTestCase(unittest.TestCase):
    def make_cursor_patch(self, cursor: MagicMock):
        return patch("app.repositories.db.open_cursor", side_effect=lambda _: cursor_context(cursor))

    def make_backend_patch(self):
        return patch("app.repositories.db.is_sqlite_connection", return_value=False)

    def test_artist_repository_postgres_branches(self) -> None:
        connection = MagicMock()
        repository = ArtistRepository(connection)
        cursor = MagicMock()
        cursor.fetchone.return_value = {"artist_mbid": "artist-1"}
        cursor.fetchall.return_value = [{"artist_mbid": str(uuid4())}]

        with self.make_backend_patch(), self.make_cursor_patch(cursor):
            repository.upsert_artist(uuid4(), discovery_depth=1, crawl_status="queued")
            repository.list_existing_artist_mbids([uuid4()])
            repository.get_artist(uuid4())
            repository.mark_fetch_succeeded(uuid4(), changed=True)
            repository.mark_fetch_failed(uuid4())

        self.assertIn("artist_name", cursor.execute.call_args_list[0].args[0])
        self.assertIn("metadata_updated_at", cursor.execute.call_args_list[0].args[0])
        self.assertIn("artist_mbid IN (%s)", cursor.execute.call_args_list[1].args[0])
        self.assertIn("WHERE artist_mbid = %s", cursor.execute.call_args_list[2].args[0])
        self.assertIn("times_fetched = times_fetched + 1", cursor.execute.call_args_list[3].args[0])
        self.assertIn("crawl_status = 'error'", cursor.execute.call_args_list[4].args[0])

    def test_similarity_edge_repository_postgres_branches(self) -> None:
        connection = MagicMock()
        repository = SimilarityEdgeRepository(connection)
        cursor = MagicMock()
        cursor.fetchall.side_effect = [
            [{"target_artist_mbid": "target-1"}],
            [{"target_artist_mbid": "target-1", "is_active": False}],
        ]

        with self.make_backend_patch(), self.make_cursor_patch(cursor):
            repository.upsert_edges(uuid4(), [{"artist_mbid": uuid4(), "score": 1.0}])
            edges = repository.list_edges_for_source(uuid4())
            repository.list_active_edges_for_source(uuid4())
            repository.mark_edges_missing(uuid4(), [uuid4()], retire_after_misses=2)

        self.assertEqual(edges, [{"target_artist_mbid": "target-1"}])
        self.assertIn("VALUES (%s, %s, %s, %s, NOW()", cursor.execute.call_args_list[0].args[0])
        self.assertIn("WHERE source_artist_mbid = %s", cursor.execute.call_args_list[1].args[0])
        self.assertIn("AND is_active = TRUE", cursor.execute.call_args_list[2].args[0])
        self.assertIn("consecutive_misses = consecutive_misses + 1", cursor.execute.call_args_list[3].args[0])

    def test_crawl_queue_repository_postgres_branches(self) -> None:
        connection = MagicMock()
        repository = CrawlQueueRepository(connection)
        cursor = MagicMock()
        cursor.fetchall.return_value = [{"id": 1}]
        cursor.fetchone.side_effect = [
            {"pending_cap": 0},  # capped pending count
            None,  # no open crawl_queue row for enqueue
            {
                "id": 2,
                "artist_mbid": str(uuid4()),
                "job_type": DISCOVERY_JOB_TYPE.EXPLORATION,
                "priority": 3.0,
                "status": "claimed",
                "attempts": 1,
                "payload": "{}",
                "run_after": "2024-01-01 00:00:00",
                "claimed_at": None,
                "finished_at": None,
                "worker_id": "worker-a",
                "last_error": None,
            },
            {"id": 2},
            None,  # for get_job
        ]

        with self.make_backend_patch(), self.make_cursor_patch(cursor):
            artist_mbid = uuid4()
            repository.enqueue_artist(
                artist_mbid,
                job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
                priority=10.0,
                payload={"seed": True},
            )
            jobs = repository.list_jobs_for_artist(artist_mbid)
            repository.claim_next_job(worker_id="worker-a", claim_timeout_seconds=60.0)
            repository.mark_job_completed(2)
            repository.mark_job_failed(2, error_message="boom")
            repository.get_job(2)

        self.assertEqual(jobs, [{"id": 1}])
        self.assertIn("pg_advisory_lock(12345)", cursor.execute.call_args_list[0].args[0])
        self.assertIn("pending_cap", cursor.execute.call_args_list[1].args[0])
        self.assertIn("LIMIT %s", cursor.execute.call_args_list[1].args[0])
        self.assertIn("FROM crawl_queue", cursor.execute.call_args_list[2].args[0])
        self.assertIn("VALUES (%s, %s, %s, %s, %s::jsonb)", cursor.execute.call_args_list[3].args[0])
        self.assertIn("crawl_status = 'queued'", cursor.execute.call_args_list[4].args[0])
        self.assertIn("pg_advisory_unlock(12345)", cursor.execute.call_args_list[5].args[0])
        self.assertIn("WHERE artist_mbid = %s", cursor.execute.call_args_list[6].args[0])
        self.assertIn("FOR UPDATE SKIP LOCKED", cursor.execute.call_args_list[7].args[0])
        self.assertIn("status = 'completed'", cursor.execute.call_args_list[8].args[0])
        self.assertIn("status = 'failed'", cursor.execute.call_args_list[9].args[0])
        self.assertIn("WHERE id = %s", cursor.execute.call_args_list[10].args[0])

    def test_fetch_run_repository_postgres_branches(self) -> None:
        connection = MagicMock()
        repository = FetchRunRepository(connection)
        cursor = MagicMock()
        cursor.fetchone.side_effect = [{"id": 41}, {"id": 41}, None]

        with self.make_backend_patch(), self.make_cursor_patch(cursor):
            run_id = repository.start_run(uuid4())
            repository.finish_run(run_id, status="succeeded", neighbor_count=5)
            run = repository.get_run(run_id)
            with self.assertRaises(RuntimeError):
                repository.start_run(uuid4())

        self.assertEqual(run_id, 41)
        self.assertEqual(run, {"id": 41})
        self.assertIn("RETURNING id", cursor.execute.call_args_list[0].args[0])
        self.assertIn("finished_at = NOW()", cursor.execute.call_args_list[1].args[0])
        self.assertIn("WHERE id = %s", cursor.execute.call_args_list[2].args[0])
