"""Centralized stdlib logging: stderr + truncating file under ``logs/``."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.config import Settings

APP_LOGGER_NAME = "app"
_CONFIGURED = False


class _WorkerIdFilter(logging.Filter):
    """Attach ``worker_id`` to every log record for format strings."""

    def __init__(self, worker_id: str) -> None:
        super().__init__()
        self._worker_id = worker_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.worker_id = self._worker_id  # type: ignore[attr-defined]
        return True


class _JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "worker_id": getattr(record, "worker_id", ""),
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exc_info"] = self.formatException(record.exc_info).strip()
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(settings: Settings, *, force: bool = False) -> None:
    """Configure the ``app`` logger with stderr and a truncating file handler.

    The log file is opened with mode ``w`` so each process start clears it.
    Idempotent unless ``force=True`` (clears and reattaches handlers).
    """
    global _CONFIGURED
    if _CONFIGURED and not force:
        return

    log_file = settings.log_file

    app_logger = logging.getLogger(APP_LOGGER_NAME)
    for handler in list(app_logger.handlers):
        handler.close()
        app_logger.removeHandler(handler)
    app_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    app_logger.propagate = False

    if settings.log_format == "json":
        formatter: logging.Formatter = _JsonFormatter()
    else:
        formatter = logging.Formatter(
            fmt=(
                "%(asctime)s %(levelname)s [%(name)s] [worker_id=%(worker_id)s] "
                "%(message)s"
            ),
            datefmt="%Y-%m-%dT%H:%M:%S",
        )

    worker_filter = _WorkerIdFilter(settings.worker_id)

    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(app_logger.level)
    stderr_handler.setFormatter(formatter)
    stderr_handler.addFilter(worker_filter)
    app_logger.addHandler(stderr_handler)

    if settings.log_to_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            log_file,
            mode="w",
            encoding="utf-8",
        )
        file_handler.setLevel(app_logger.level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(worker_filter)
        app_logger.addHandler(file_handler)

    _CONFIGURED = True


def reset_logging_configuration_for_tests() -> None:
    """Remove handlers and allow :func:`setup_logging` to run again (tests only)."""
    global _CONFIGURED
    app_logger = logging.getLogger(APP_LOGGER_NAME)
    for handler in list(app_logger.handlers):
        handler.close()
        app_logger.removeHandler(handler)
    app_logger.propagate = True
    _CONFIGURED = False
