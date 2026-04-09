from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from app import main as app_main
from app.config import Settings


def make_settings() -> Settings:
    return Settings(
        app_env="test",
        log_level="DEBUG",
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
        db_host="db.example",
        db_port=5432,
        db_name="listenbrainz_graph",
        db_user="tester",
        db_password="secret",
        db_sslmode="disable",
    )


class AppMainTestCase(unittest.TestCase):
    def test_parse_args_defaults(self) -> None:
        with patch("sys.argv", ["main.py"]):
            args = app_main.parse_args()

        self.assertFalse(args.once)

    def test_main_runs_once_when_requested(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        worker = MagicMock()

        with (
            patch("sys.argv", ["main.py", "--once"]),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.db.connect_runtime", return_value=connection),
            patch("app.main.CrawlWorker", return_value=worker),
        ):
            result = app_main.main()

        self.assertEqual(result, 0)
        worker.run_once.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_main_runs_forever_by_default(self) -> None:
        connection = MagicMock()
        settings = make_settings()
        worker = MagicMock()

        with (
            patch("sys.argv", ["main.py"]),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.db.connect_runtime", return_value=connection),
            patch("app.main.CrawlWorker", return_value=worker),
        ):
            result = app_main.main()

        self.assertEqual(result, 0)
        worker.run_forever.assert_called_once_with()
        connection.close.assert_called_once_with()
