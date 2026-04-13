from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


DEFAULT_ENV_FILE = ".env"


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False

    raise ValueError(f"Invalid boolean value: {value!r}")


def _as_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    return int(value)


def _as_float(value: str | None, default: float) -> float:
    if value is None or value.strip() == "":
        return default
    return float(value)


@dataclass(frozen=True)
class Settings:
    app_env: str
    log_level: str
    database_backend: str
    listenbrainz_base_url: str
    request_timeout_seconds: float
    request_max_retries: int
    request_backoff_seconds: float
    request_min_interval_seconds: float
    worker_id: str
    poll_interval_seconds: float
    queue_claim_timeout_seconds: float
    refresh_interval_seconds: float
    refresh_job_priority: float
    crawl_queue_pending_limit: int
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_sslmode: str

    @property
    def database_dsn(self) -> str:
        """Build a libpq-style DSN string for PostgreSQL connections."""
        parts = [
            f"host={self.db_host}",
            f"port={self.db_port}",
            f"dbname={self.db_name}",
            f"user={self.db_user}",
            f"sslmode={self.db_sslmode}",
        ]
        if self.db_password:
            parts.append(f"password={self.db_password}")
        return " ".join(parts)


def load_settings(env_file: str | Path | None = None) -> Settings:
    """Load application settings from environment variables and an optional env file."""
    selected_env_file = Path(env_file or DEFAULT_ENV_FILE)
    load_dotenv(selected_env_file, override=False)

    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        # database_backend=os.getenv("DATABASE_BACKEND", "sqlite_memory"),
        database_backend=os.getenv("DATABASE_BACKEND", "postgres"),
        listenbrainz_base_url=os.getenv(
            "LISTENBRAINZ_BASE_URL",
            "https://labs.api.listenbrainz.org",
        ).rstrip("/"),
        request_timeout_seconds=_as_float(
            os.getenv("REQUEST_TIMEOUT_SECONDS"),
            10.0,
        ),
        request_max_retries=_as_int(
            os.getenv("REQUEST_MAX_RETRIES"),
            3,
        ),
        request_backoff_seconds=_as_float(
            os.getenv("REQUEST_BACKOFF_SECONDS"),
            0.5,
        ),
        request_min_interval_seconds=_as_float(
            os.getenv("REQUEST_MIN_INTERVAL_SECONDS"),
            0.5,
        ),
        worker_id=os.getenv("WORKER_ID", "worker-1"),
        poll_interval_seconds=_as_float(
            os.getenv("POLL_INTERVAL_SECONDS"),
            5.0,
        ),
        queue_claim_timeout_seconds=_as_float(
            os.getenv("QUEUE_CLAIM_TIMEOUT_SECONDS"),
            300.0,
        ),
        refresh_interval_seconds=_as_float(
            os.getenv("REFRESH_INTERVAL_SECONDS"),
            86400.0,
        ),
        refresh_job_priority=_as_float(
            os.getenv("REFRESH_JOB_PRIORITY"),
            0.5,
        ),
        crawl_queue_pending_limit=_as_int(
            os.getenv("CRAWL_QUEUE_PENDING_LIMIT"),
            1000000,
        ),
        db_host=os.getenv("DB_HOST", "127.0.0.1"),
        db_port=_as_int(os.getenv("DB_PORT"), 5432),
        db_name=os.getenv("DB_NAME", "discoveri_listenbrainz_graph"),
        # db_user=os.getenv("DB_USER", "postgres"),
        # db_password=os.getenv("DB_PASSWORD", ""),
        db_user=os.getenv("DB_USER", "local_test"),
        db_password=os.getenv("DB_PASSWORD", "local_test"),
        db_sslmode=os.getenv("DB_SSLMODE", "prefer"),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return load_settings()
