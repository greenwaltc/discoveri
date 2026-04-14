from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import config
from app.config import Settings


class ConfigTestCase(unittest.TestCase):
    def tearDown(self) -> None:
        config.get_settings.cache_clear()

    def test_as_bool_supports_common_true_false_values(self) -> None:
        self.assertTrue(config._as_bool("true", False))
        self.assertTrue(config._as_bool("On", False))
        self.assertFalse(config._as_bool("false", True))
        self.assertFalse(config._as_bool("0", True))
        self.assertTrue(config._as_bool(None, True))

    def test_as_bool_rejects_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            config._as_bool("sometimes", False)

    def test_as_int_and_as_float_fall_back_to_defaults(self) -> None:
        self.assertEqual(config._as_int(None, 5), 5)
        self.assertEqual(config._as_int("", 5), 5)
        self.assertEqual(config._as_int("7", 5), 7)
        self.assertEqual(config._as_float(None, 1.5), 1.5)
        self.assertEqual(config._as_float("", 1.5), 1.5)
        self.assertEqual(config._as_float("2.5", 1.5), 2.5)

    def test_load_settings_reads_values_from_env_file(self) -> None:
        with TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / ".env.test"
            env_path.write_text(
                "\n".join(
                    [
                        "APP_ENV=production",
                        "LOG_LEVEL=DEBUG",
                        "LOG_FILE=logs/from_env_test.log",
                        "LOG_FORMAT=text",
                        "LOG_TO_FILE=true",
                        "SEED_ARTISTS_FROM_JSONL=true",
                        "DATABASE_BACKEND=postgres",
                        "LISTENBRAINZ_BASE_URL=https://example.test/",
                        "REQUEST_TIMEOUT_SECONDS=7.5",
                        "REQUEST_MAX_RETRIES=4",
                        "REQUEST_BACKOFF_SECONDS=2.5",
                        "REQUEST_MIN_INTERVAL_SECONDS=0.25",
                        "WORKER_ID=worker-x",
                        "POLL_INTERVAL_SECONDS=12",
                        "QUEUE_CLAIM_TIMEOUT_SECONDS=45",
                        "REFRESH_INTERVAL_SECONDS=7200",
                        "REFRESH_JOB_PRIORITY=0.75",
                        "DB_HOST=db.internal",
                        "DB_PORT=6543",
                        "DB_NAME=graphdb",
                        "DB_USER=graphuser",
                        "DB_PASSWORD=secret",
                        "DB_SSLMODE=require",
                    ]
                ),
                encoding="utf-8",
            )

            keys = [
                "APP_ENV",
                "LOG_LEVEL",
                "LOG_FILE",
                "LOG_FORMAT",
                "LOG_TO_FILE",
                "SEED_ARTISTS_FROM_JSONL",
                "DATABASE_BACKEND",
                "LISTENBRAINZ_BASE_URL",
                "REQUEST_TIMEOUT_SECONDS",
                "REQUEST_MAX_RETRIES",
                "REQUEST_BACKOFF_SECONDS",
                "REQUEST_MIN_INTERVAL_SECONDS",
                "WORKER_ID",
                "POLL_INTERVAL_SECONDS",
                "QUEUE_CLAIM_TIMEOUT_SECONDS",
                "REFRESH_INTERVAL_SECONDS",
                "REFRESH_JOB_PRIORITY",
                "CRAWL_QUEUE_PENDING_LIMIT",
                "DB_HOST",
                "DB_PORT",
                "DB_NAME",
                "DB_USER",
                "DB_PASSWORD",
                "DB_SSLMODE",
            ]
            original_env = {key: os.environ.get(key) for key in keys}
            try:
                for key in keys:
                    os.environ.pop(key, None)
                settings = config.load_settings(env_path)
            finally:
                for key, value in original_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

        self.assertEqual(settings.app_env, "production")
        self.assertEqual(settings.log_level, "DEBUG")
        self.assertEqual(settings.log_file, Path("logs/from_env_test.log"))
        self.assertTrue(settings.log_to_file)
        self.assertTrue(settings.seed_artists_from_jsonl)
        self.assertEqual(settings.log_format, "text")
        self.assertEqual(settings.database_backend, "postgres")
        self.assertEqual(settings.listenbrainz_base_url, "https://example.test")
        self.assertEqual(settings.request_timeout_seconds, 7.5)
        self.assertEqual(settings.request_max_retries, 4)
        self.assertEqual(settings.request_backoff_seconds, 2.5)
        self.assertEqual(settings.request_min_interval_seconds, 0.25)
        self.assertEqual(settings.worker_id, "worker-x")
        self.assertEqual(settings.poll_interval_seconds, 12.0)
        self.assertEqual(settings.queue_claim_timeout_seconds, 45.0)
        self.assertEqual(settings.refresh_interval_seconds, 7200.0)
        self.assertEqual(settings.refresh_job_priority, 0.75)
        self.assertEqual(settings.db_host, "db.internal")
        self.assertEqual(settings.db_port, 6543)
        self.assertEqual(settings.db_name, "graphdb")
        self.assertEqual(settings.db_user, "graphuser")
        self.assertEqual(settings.db_password, "secret")
        self.assertEqual(settings.db_sslmode, "require")

    def test_load_settings_default_log_format_is_json_when_unset(self) -> None:
        keys = ("LOG_FORMAT", "LOG_FILE")
        original = {k: os.environ.get(k) for k in keys}
        try:
            for k in keys:
                os.environ.pop(k, None)
            settings = config.load_settings(
                Path(__file__).resolve().parent / "nonexistent_env_file_xyz.env"
            )
        finally:
            for k, v in original.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(settings.log_to_file, False)
        self.assertFalse(settings.seed_artists_from_jsonl)
        self.assertEqual(settings.log_format, "json")

    def test_database_dsn_omits_blank_password(self) -> None:
        settings = Settings(
            app_env="test",
            log_level="INFO",
            log_file=Path("logs/app.log"),
            log_format="text",
            database_backend="sqlite_memory",
            listenbrainz_base_url="https://labs.api.listenbrainz.org",
            request_timeout_seconds=10.0,
            request_max_retries=3,
            request_backoff_seconds=1.0,
            request_min_interval_seconds=1.0,
            worker_id="worker-1",
            poll_interval_seconds=5.0,
            queue_claim_timeout_seconds=300.0,
            refresh_interval_seconds=86400.0,
            refresh_job_priority=0.5,
            crawl_queue_pending_limit=10000,
            db_host="localhost",
            db_port=5432,
            db_name="listenbrainz_graph",
            db_user="postgres",
            db_password="",
            db_sslmode="prefer",
        )

        self.assertNotIn("password=", settings.database_dsn)

    def test_get_settings_uses_cache(self) -> None:
        settings = Settings(
            app_env="test",
            log_level="INFO",
            log_file=Path("logs/app.log"),
            log_format="text",
            database_backend="sqlite_memory",
            listenbrainz_base_url="https://labs.api.listenbrainz.org",
            request_timeout_seconds=10.0,
            request_max_retries=3,
            request_backoff_seconds=1.0,
            request_min_interval_seconds=1.0,
            worker_id="worker-1",
            poll_interval_seconds=5.0,
            queue_claim_timeout_seconds=300.0,
            refresh_interval_seconds=86400.0,
            refresh_job_priority=0.5,
            crawl_queue_pending_limit=10000,
            db_host="localhost",
            db_port=5432,
            db_name="listenbrainz_graph",
            db_user="postgres",
            db_password="",
            db_sslmode="prefer",
        )
        config.get_settings.cache_clear()

        with patch("app.config.load_settings", return_value=settings) as load_mock:
            first = config.get_settings()
            second = config.get_settings()

        self.assertIs(first, settings)
        self.assertIs(second, settings)
        load_mock.assert_called_once_with()
