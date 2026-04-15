from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, mock_open, patch

from psycopg.rows import dict_row

from app import db
from app.config import Settings


def make_settings() -> Settings:
    return Settings(
        app_env="test",
        log_level="DEBUG",
        log_file=Path(tempfile.gettempdir()) / "listenbrainz_graph_db_test.log",
        log_format="text",
        database_backend="postgres",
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
        db_host="db.example",
        db_port=5432,
        db_name="listenbrainz_graph",
        db_user="tester",
        db_password="secret",
        db_sslmode="disable",
    )


class DatabaseHelpersTestCase(unittest.TestCase):
    def test_connect_uses_expected_psycopg_arguments(self) -> None:
        settings = make_settings()

        with patch("app.db.psycopg.connect") as connect_mock:
            db.connect(settings)

        connect_mock.assert_called_once_with(
            settings.database_dsn,
            autocommit=False,
            row_factory=dict_row,
        )

    def test_connect_runtime_supports_sqlite_memory_backend(self) -> None:
        settings = make_settings()
        settings = Settings(**{**settings.__dict__, "database_backend": "sqlite_memory"})

        connection = db.connect_runtime(settings)

        try:
            self.assertIsInstance(connection, sqlite3.Connection)
        finally:
            connection.close()

    def test_connect_runtime_supports_postgres_backend(self) -> None:
        settings = make_settings()
        connection = MagicMock()

        with patch("app.db.connect", return_value=connection) as connect_mock:
            result = db.connect_runtime(settings)

        self.assertIs(result, connection)
        connect_mock.assert_called_once_with(settings)

    def test_connect_runtime_rejects_unknown_backend(self) -> None:
        settings = make_settings()
        settings = Settings(**{**settings.__dict__, "database_backend": "mystery"})

        with self.assertRaises(ValueError):
            db.connect_runtime(settings)

    def test_get_connection_closes_connection(self) -> None:
        connection = MagicMock()

        with patch("app.db.connect", return_value=connection):
            with db.get_connection():
                pass

        connection.close.assert_called_once_with()

    def test_transaction_commits_on_success(self) -> None:
        connection = MagicMock()

        with db.transaction(connection):
            pass

        connection.commit.assert_called_once_with()
        connection.rollback.assert_not_called()

    def test_transaction_rolls_back_on_error(self) -> None:
        connection = MagicMock()

        with self.assertRaises(RuntimeError):
            with db.transaction(connection):
                raise RuntimeError("boom")

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_ping_executes_select_one(self) -> None:
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value = cursor

        with patch("app.db.connect", return_value=connection):
            db.ping()

        cursor.execute.assert_called_once_with("SELECT 1")

    def test_apply_sql_file_executes_sql_text(self) -> None:
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        sql_path = Path("/tmp/schema.sql")

        with patch("app.db.connect", return_value=connection):
            with patch("builtins.open", mock_open(read_data="SELECT 42;")):
                db.apply_sql_file(str(sql_path))

        cursor.execute.assert_called_once_with("SELECT 42;")
        connection.commit.assert_called_once_with()

    def test_apply_sql_file_to_connection_uses_postgres_cursor_path(self) -> None:
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        sql_path = Path("/tmp/schema.sql")

        with patch("builtins.open", mock_open(read_data="SELECT 99;")):
            db.apply_sql_file_to_connection(connection, str(sql_path))

        cursor.execute.assert_called_once_with("SELECT 99;")
        connection.commit.assert_called_once_with()

    def test_create_in_memory_connection_initializes_schema(self) -> None:
        connection = db.create_in_memory_connection()

        try:
            cursor = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                ORDER BY name
                """
            )
            table_names = {row["name"] for row in cursor.fetchall()}
            artist_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(artists)").fetchall()
            }
        finally:
            connection.close()

        self.assertTrue(
            {
                "artist_fetch_runs",
                "artist_similarity_edges",
                "artists",
                "crawl_queue",
            }.issubset(table_names)
        )
        self.assertTrue(
            {
                "artist_name",
                "artist_type",
                "artist_country",
                "artist_disambiguation",
                "metadata_source",
                "metadata_updated_at",
            }.issubset(artist_columns)
        )

    def test_list_migration_paths_includes_artist_metadata_migration(self) -> None:
        migrations = [path.name for path in db.list_migration_paths()]

        self.assertIn("001_init.sql", migrations)
        self.assertIn("002_artist_metadata.sql", migrations)

    def test_apply_sql_file_to_sqlite_connection_uses_translated_schema(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        try:
            db.apply_sql_file_to_connection(connection, str(db.SCHEMA_PATH))
            row = connection.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'crawl_queue'"
            ).fetchone()
        finally:
            connection.close()

        self.assertIsNotNone(row)
        self.assertIn("AUTOINCREMENT", row["sql"])
