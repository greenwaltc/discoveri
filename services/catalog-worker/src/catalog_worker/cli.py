"""Import one pinned snapshot using a single direct PostgreSQL session."""

import lzma
import os
import sqlite3
import sys
import tarfile
import time
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

import psycopg
import yaml

from .catalog import allowlist
from .config import WorkerConfig
from .publication import import_snapshot
from .reporting import event, message
from .source import resolve

MAX_ATTEMPTS = 3
CONNECT_TIMEOUT_SECONDS = 10


def transient(exc: Exception) -> bool:
    if isinstance(exc, HTTPError):
        return exc.code == 429 or 500 <= exc.code < 600
    if isinstance(exc, psycopg.OperationalError):
        return not exc.sqlstate or exc.sqlstate.startswith("08")
    return isinstance(exc, (TimeoutError, ConnectionError, IncompleteRead, URLError))


def main() -> int:
    snapshot = None
    try:
        config = WorkerConfig.parse(sys.argv[1:], os.environ)
        listed, revision = allowlist(config.mode, config.allowlist)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                # LATEST can advance between attempts. Reconnect using the manifest already pinned.
                if snapshot is None:
                    snapshot = resolve(config.snapshot, config.directory, config.dump_base_url)
                with psycopg.connect(
                    config.database_url,
                    autocommit=True,
                    connect_timeout=CONNECT_TIMEOUT_SECONDS,
                    application_name="catalog-worker",
                ) as db:
                    import_snapshot(
                        db,
                        snapshot,
                        config.mode,
                        listed,
                        revision,
                        config.batch_size,
                        config.cache_dir,
                    )
                return 0
            except (OSError, IncompleteRead, psycopg.OperationalError) as exc:
                if attempt == MAX_ATTEMPTS or not transient(exc):
                    raise
                event("retry", attempt=attempt, reason=message(exc))
                time.sleep(2 ** (attempt - 1))
    except (
        ValueError,
        TypeError,
        OSError,
        EOFError,
        IncompleteRead,
        tarfile.TarError,
        lzma.LZMAError,
        psycopg.Error,
        sqlite3.Error,
        yaml.YAMLError,
    ) as exc:
        print(message(exc), file=sys.stderr)
    return 1
