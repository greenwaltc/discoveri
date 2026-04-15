from __future__ import annotations

from contextlib import contextmanager
import logging
from pathlib import Path
import re
import sqlite3
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from app.config import Settings, get_settings

_logger = logging.getLogger(__name__)


MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "sql"
SCHEMA_PATH = MIGRATIONS_DIR / "001_init.sql"


def connect(settings: Settings | None = None) -> psycopg.Connection:
    """Create a PostgreSQL connection using the configured application settings."""
    active_settings = settings or get_settings()
    try:
        return psycopg.connect(
            active_settings.database_dsn,
            autocommit=False,
            row_factory=dict_row,
        )
    except Exception:
        _logger.warning(
            "PostgreSQL connection failed (host=%s port=%s dbname=%s user=%s)",
            active_settings.db_host,
            active_settings.db_port,
            active_settings.db_name,
            active_settings.db_user,
            exc_info=True,
        )
        raise


def connect_runtime(
    settings: Settings | None = None,
) -> psycopg.Connection | sqlite3.Connection:
    """Create the configured runtime database connection for the application."""
    active_settings = settings or get_settings()
    if active_settings.database_backend == "sqlite_memory":
        return create_in_memory_connection()
    if active_settings.database_backend == "postgres":
        return connect(active_settings)
    raise ValueError(
        "DATABASE_BACKEND must be either 'sqlite_memory' or 'postgres'"
    )


def create_in_memory_connection(
    schema_path: str | Path | None = None,
) -> sqlite3.Connection:
    """Create an in-memory SQLite database initialized from SQL migrations."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    # Tests reuse production migrations so persistence checks exercise the same
    # tables and indexes, with only a thin SQL-compatibility shim.
    if schema_path is None:
        apply_sql_migrations_to_connection(connection)
    else:
        apply_sql_file_to_connection(connection, str(schema_path))
    return connection


@contextmanager
def open_cursor(
    connection: psycopg.Connection | sqlite3.Connection,
) -> Iterator[psycopg.Cursor | sqlite3.Cursor]:
    """Yield a cursor for PostgreSQL or SQLite and always close it on exit."""
    cursor = connection.cursor()
    try:
        yield cursor
    finally:
        cursor.close()


@contextmanager
def get_connection(
    settings: Settings | None = None,
) -> Iterator[psycopg.Connection]:
    """Yield a PostgreSQL connection and always close it on exit."""
    connection = connect(settings=settings)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def transaction(
    connection: psycopg.Connection | sqlite3.Connection,
) -> Iterator[psycopg.Connection | sqlite3.Connection]:
    """Wrap work in a transaction that commits on success and rolls back on failure."""
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def ping(settings: Settings | None = None) -> None:
    """Verify that a PostgreSQL connection can execute a trivial query."""
    with get_connection(settings=settings) as connection:
        with open_cursor(connection) as cursor:
            cursor.execute("SELECT 1")


def apply_sql_file(path: str, settings: Settings | None = None) -> None:
    """Apply a SQL file to the configured PostgreSQL database."""
    with open(path, "r", encoding="utf-8") as handle:
        sql = handle.read()

    with get_connection(settings=settings) as connection:
        with transaction(connection):
            with open_cursor(connection) as cursor:
                cursor.execute(sql)


def list_migration_paths(migrations_dir: str | Path | None = None) -> list[Path]:
    """Return SQL migration files sorted by filename."""
    sql_dir = Path(migrations_dir) if migrations_dir is not None else MIGRATIONS_DIR
    return sorted(sql_dir.glob("[0-9][0-9][0-9]_*.sql"))


def apply_sql_migrations(
    settings: Settings | None = None,
    *,
    migrations_dir: str | Path | None = None,
) -> None:
    """Apply all SQL migration files to the configured PostgreSQL database."""
    for migration_path in list_migration_paths(migrations_dir):
        apply_sql_file(str(migration_path), settings=settings)


def apply_sql_file_to_connection(
    connection: psycopg.Connection | sqlite3.Connection,
    path: str,
) -> None:
    """Apply a SQL file to an existing PostgreSQL or SQLite connection."""
    with open(path, "r", encoding="utf-8") as handle:
        sql = handle.read()

    if is_sqlite_connection(connection):
        connection.executescript(translate_postgres_sql_to_sqlite(sql))
        connection.commit()
        return

    with transaction(connection):
        with open_cursor(connection) as cursor:
            cursor.execute(sql)


def apply_sql_migrations_to_connection(
    connection: psycopg.Connection | sqlite3.Connection,
    *,
    migrations_dir: str | Path | None = None,
) -> None:
    """Apply all SQL migration files to an existing PostgreSQL or SQLite connection."""
    for migration_path in list_migration_paths(migrations_dir):
        apply_sql_file_to_connection(connection, str(migration_path))


def is_sqlite_connection(
    connection: psycopg.Connection | sqlite3.Connection,
) -> bool:
    """Return whether the provided connection is a SQLite connection."""
    return isinstance(connection, sqlite3.Connection)


def translate_postgres_sql_to_sqlite(sql: str) -> str:
    """Translate the bootstrap PostgreSQL schema into SQLite-compatible SQL."""
    translated = sql
    # The crawler is PostgreSQL-first. This translation exists only so the
    # offline test suite can verify real persistence without a live Postgres.
    translated = translated.replace("BEGIN;\n\n", "")
    translated = translated.replace("\nCOMMIT;", "\n")
    translated = translated.replace(
        "id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY",
        "id INTEGER PRIMARY KEY AUTOINCREMENT",
    )
    translated = translated.replace("TIMESTAMPTZ", "TEXT")
    translated = translated.replace("DOUBLE PRECISION", "REAL")
    translated = translated.replace("UUID", "TEXT")
    translated = translated.replace("BOOLEAN", "INTEGER")
    translated = translated.replace("ADD COLUMN IF NOT EXISTS", "ADD COLUMN")
    translated = translated.replace("JSONB", "TEXT")
    translated = translated.replace("NOW()", "CURRENT_TIMESTAMP")
    translated = translated.replace("'{}'::TEXT", "'{}'")
    translated = translated.replace("'{}'::JSONB", "'{}'")
    translated = re.sub(r"\bTRUE\b", "1", translated)
    translated = re.sub(r"\bFALSE\b", "0", translated)
    return translated
