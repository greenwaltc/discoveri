from __future__ import annotations

import json
import logging
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from app.config import Settings
from app.logging_config import (
    APP_LOGGER_NAME,
    reset_logging_configuration_for_tests,
    setup_logging,
)


def _make_settings(log_file: Path) -> Settings:
    return Settings(
        app_env="test",
        log_level="INFO",
        log_file=log_file,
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
        refresh_interval_seconds=86400.0,
        refresh_job_priority=0.5,
        crawl_queue_pending_limit=10000,
        db_host="localhost",
        db_port=5432,
        db_name="listenbrainz_graph",
        db_user="postgres",
        db_password="",
        db_sslmode="disable",
    )


class LoggingConfigTestCase(unittest.TestCase):
    def tearDown(self) -> None:
        reset_logging_configuration_for_tests()
        logging.getLogger(APP_LOGGER_NAME).handlers.clear()

    def test_setup_logging_writes_to_file_and_truncates_on_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "app.log"
            settings = _make_settings(log_path)
            settings = replace(settings, log_to_file=True)
            setup_logging(settings, force=True)
            log = logging.getLogger(f"{APP_LOGGER_NAME}.probe")
            log.info("first_run")

            self.assertTrue(log_path.is_file())
            self.assertIn("first_run", log_path.read_text(encoding="utf-8"))

            setup_logging(settings, force=True)
            log.info("second_run_only")
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("second_run_only", text)
            self.assertNotIn("first_run", text)

    def test_setup_logging_does_not_create_log_file_when_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "app.log"
            settings = _make_settings(log_path)
            settings = replace(settings, log_to_file=False)
            setup_logging(settings, force=True)
            self.assertFalse(log_path.exists())

            log = logging.getLogger(f"{APP_LOGGER_NAME}.probe")
            log.info("stderr_only")
            self.assertFalse(log_path.exists())

    def test_json_log_format_writes_json_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "json.log"
            base = _make_settings(log_path)
            settings = replace(base, log_format="json", log_to_file=True)
            setup_logging(settings, force=True)
            log = logging.getLogger(f"{APP_LOGGER_NAME}.jsonprobe")
            log.warning("hello_json")

            line = log_path.read_text(encoding="utf-8").strip().splitlines()[-1]
            payload = json.loads(line)
            self.assertEqual(payload["message"], "hello_json")
            self.assertEqual(payload["worker_id"], "test-worker")
            self.assertIn("T", payload["ts"])
