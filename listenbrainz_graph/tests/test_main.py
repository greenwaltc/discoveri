from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, patch
from uuid import UUID

from app import db, main as app_main
from app.config import Settings
from app.repositories import ArtistRepository, CrawlQueueRepository
from app.types import DISCOVERY_JOB_TYPE


def make_settings(*, seed_artists_from_jsonl: bool = False) -> Settings:
    return Settings(
        app_env="test",
        log_level="DEBUG",
        log_file=Path(tempfile.gettempdir()) / "listenbrainz_graph_main_test.log",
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
        seed_artists_from_jsonl=seed_artists_from_jsonl,
    )


class AppMainTestCase(unittest.TestCase):
    def test_parse_args_defaults(self) -> None:
        with patch("sys.argv", ["main.py"]):
            args = app_main.parse_args()

        self.assertFalse(args.once)

    def test_main_runs_once_when_requested(self) -> None:
        import app.config as config
        config.get_settings.cache_clear()
        connection = MagicMock()
        settings = make_settings(seed_artists_from_jsonl=True)
        worker = MagicMock()

        with (
            patch("sys.argv", ["main.py", "--once"]),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.setup_logging"),
            patch("app.main.db.connect_runtime", return_value=connection),
            patch("app.main.CrawlWorker", return_value=worker),
            patch("app.main.seed_artist_jobs") as seed_mock,
        ):
            result = app_main.main()

        self.assertEqual(result, 0)
        seed_mock.assert_called_once_with(connection)
        worker.run_once.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_main_runs_forever_by_default(self) -> None:
        import app.config as config
        config.get_settings.cache_clear()
        connection = MagicMock()
        settings = make_settings(seed_artists_from_jsonl=True)
        worker = MagicMock()

        with (
            patch("sys.argv", ["main.py"]),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.setup_logging"),
            patch("app.main.db.connect_runtime", return_value=connection),
            patch("app.main.CrawlWorker", return_value=worker),
            patch("app.main.seed_artist_jobs") as seed_mock,
        ):
            result = app_main.main()

        self.assertEqual(result, 0)
        seed_mock.assert_called_once_with(connection)
        worker.run_forever.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_main_skips_seeding_when_disabled(self) -> None:
        import app.config as config

        config.get_settings.cache_clear()
        connection = MagicMock()
        settings = make_settings(seed_artists_from_jsonl=False)
        worker = MagicMock()

        with (
            patch("sys.argv", ["main.py"]),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.setup_logging"),
            patch("app.main.db.connect_runtime", return_value=connection),
            patch("app.main.CrawlWorker", return_value=worker),
            patch("app.main.seed_artist_jobs") as seed_mock,
        ):
            result = app_main.main()

        self.assertEqual(result, 0)
        seed_mock.assert_not_called()
        worker.run_forever.assert_called_once_with()
        connection.close.assert_called_once_with()


class SeedArtistJobsTestCase(unittest.TestCase):
    """Test cases for the seed_artist_jobs function."""
    
    def setUp(self) -> None:
        """Create an in-memory database for each test."""
        self.connection = db.create_in_memory_connection()
        self.artist_repo = ArtistRepository(self.connection)
        self.queue_repo = CrawlQueueRepository(self.connection)
        self.temp_dir = tempfile.TemporaryDirectory()
        
    def tearDown(self) -> None:
        """Clean up after each test."""
        self.connection.close()
        self.temp_dir.cleanup()
    
    def _create_artist_file(self, artists: list[dict]) -> str:
        """Helper to create a temporary JSONL file with artist data."""
        filepath = Path(self.temp_dir.name) / "test_artists.jsonl"
        with open(filepath, "w", encoding="utf-8") as f:
            for artist in artists:
                f.write(json.dumps(artist) + "\n")
        return str(filepath)
    
    def test_seed_artist_jobs_creates_artists_and_queues_jobs(self) -> None:
        """Test that seed_artist_jobs creates artists and enqueues discovery jobs."""
        artists = [
            {
                "artist_name": "Artist One",
                "artist_mbid": "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"
            },
            {
                "artist_name": "Artist Two",
                "artist_mbid": "b071f9fa-14b0-4217-8e97-eb41da73f598"
            },
        ]
        data_file = self._create_artist_file(artists)
        
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        # Verify artists were created
        artist_one = self.artist_repo.get_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        artist_two = self.artist_repo.get_artist(
            UUID("b071f9fa-14b0-4217-8e97-eb41da73f598")
        )
        
        self.assertIsNotNone(artist_one)
        self.assertEqual(artist_one["discovery_depth"], 0)
        self.assertEqual(artist_one["crawl_status"], "queued")
        self.assertEqual(artist_one["priority_score"], 1.0)
        
        self.assertIsNotNone(artist_two)
        self.assertEqual(artist_two["discovery_depth"], 0)
        
        # Verify jobs were queued
        jobs_one = self.queue_repo.list_jobs_for_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        jobs_two = self.queue_repo.list_jobs_for_artist(
            UUID("b071f9fa-14b0-4217-8e97-eb41da73f598")
        )
        
        self.assertEqual(len(jobs_one), 1)
        self.assertEqual(len(jobs_two), 1)
        self.assertEqual(jobs_one[0]["job_type"], DISCOVERY_JOB_TYPE.EXPLORATION.value)
        self.assertEqual(jobs_two[0]["job_type"], DISCOVERY_JOB_TYPE.EXPLORATION.value)
    
    def test_seed_artist_jobs_avoids_duplicate_jobs_on_second_call(self) -> None:
        """Test that seed_artist_jobs is idempotent and avoids duplicates."""
        artists = [
            {
                "artist_name": "Artist One",
                "artist_mbid": "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"
            },
        ]
        data_file = self._create_artist_file(artists)
        
        # First seeding
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        # Second seeding (should not create duplicates)
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        # Verify only one job exists
        jobs = self.queue_repo.list_jobs_for_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        
        self.assertEqual(len(jobs), 1)
    
    def test_seed_artist_jobs_handles_missing_file_gracefully(self) -> None:
        """Test that seed_artist_jobs handles missing data files gracefully."""
        # Should not raise an exception
        app_main.seed_artist_jobs(
            self.connection,
            data_file="/nonexistent/path/artists.jsonl"
        )
        
        # Verify no artists were created
        jobs = self.queue_repo.list_jobs_for_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        self.assertEqual(len(jobs), 0)
    
    def test_seed_artist_jobs_skips_empty_lines(self) -> None:
        """Test that seed_artist_jobs handles files with empty lines."""
        artists = [
            {
                "artist_name": "Artist One",
                "artist_mbid": "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"
            },
            # Empty line will be added manually
        ]
        
        # Create file with empty line
        filepath = Path(self.temp_dir.name) / "test_artists_empty.jsonl"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(json.dumps(artists[0]) + "\n")
            f.write("\n")  # Empty line
            f.write(json.dumps(artists[0]) + "\n")  # Duplicate
        
        app_main.seed_artist_jobs(self.connection, data_file=str(filepath))
        
        # Verify only one artist was created
        jobs = self.queue_repo.list_jobs_for_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        self.assertEqual(len(jobs), 1)
    
    def test_seed_artist_jobs_sets_correct_metadata(self) -> None:
        """Test that seed_artist_jobs sets correct artist metadata."""
        artists = [
            {
                "artist_name": "The Beatles",
                "artist_mbid": "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d",
                "country": "GB",
            },
        ]
        data_file = self._create_artist_file(artists)
        
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        artist = self.artist_repo.get_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        
        # Verify metadata
        self.assertEqual(artist["discovery_depth"], 0)
        self.assertEqual(artist["crawl_status"], "queued")
        self.assertEqual(artist["priority_score"], 1.0)
        self.assertEqual(artist["artist_name"], "The Beatles")
        self.assertEqual(artist["artist_country"], "GB")
        self.assertEqual(artist["metadata_source"], "musicbrainz")
        self.assertIsNotNone(artist["metadata_updated_at"])
        self.assertEqual(artist["times_fetched"], 0)
        self.assertEqual(artist["times_changed"], 0)
    
    def test_seed_artist_jobs_enqueues_jobs_with_correct_parameters(self) -> None:
        """Test that seed_artist_jobs enqueues jobs with correct parameters."""
        artists = [
            {
                "artist_name": "Test Artist",
                "artist_mbid": "b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d"
            },
        ]
        data_file = self._create_artist_file(artists)
        
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        jobs = self.queue_repo.list_jobs_for_artist(
            UUID("b10bbbfc-cf9e-42e0-be17-e2c3e1d2600d")
        )
        
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job["job_type"], DISCOVERY_JOB_TYPE.EXPLORATION.value)
        self.assertEqual(job["priority"], 1.0)
        self.assertEqual(job["status"], "pending")
        self.assertIn("artist_mbid", job)
    
    def test_seed_artist_jobs_handles_large_batch(self) -> None:
        """Test that seed_artist_jobs handles a large batch of artists."""
        # Create 25 artists
        artists = [
            {
                "artist_name": f"Artist {i}",
                "artist_mbid": f"b10bbbfc-cf9e-42e0-be17-{i:012d}"
            }
            for i in range(25)
        ]
        data_file = self._create_artist_file(artists)
        
        app_main.seed_artist_jobs(self.connection, data_file=data_file)
        
        # Verify all artists were created
        for i in range(25):
            artist_mbid = UUID(f"b10bbbfc-cf9e-42e0-be17-{i:012d}")
            artist = self.artist_repo.get_artist(artist_mbid)
            self.assertIsNotNone(artist, f"Artist {i} should exist")
            
            # Verify job was enqueued
            jobs = self.queue_repo.list_jobs_for_artist(artist_mbid)
            self.assertEqual(len(jobs), 1, f"Artist {i} should have exactly 1 job")
