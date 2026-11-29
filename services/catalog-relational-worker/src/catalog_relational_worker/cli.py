"""Refresh Discoveri from a dated MusicBrainz core snapshot."""

import argparse
import hashlib
import os
import re
import signal
import tarfile
from pathlib import Path
from time import sleep
from uuid import UUID

import psycopg
import yaml

from .publication import publish
from .reporting import event, message
from .source import DATE_PATTERN, resolve
from .transfer import transient_http_error


def cancelled(_signum: int, _frame: object) -> None:
    raise InterruptedError("Relational import cancelled")


def allowlist(mode: str, path: Path | None) -> list[str]:
    if mode == "full":
        if path is not None:
            raise ValueError("An allowlist applies only to subset mode")
        return []
    if path is None:
        raise ValueError("Subset mode requires --allowlist")
    content = yaml.safe_load(path.read_text())
    if not isinstance(content, list) or not content:
        raise ValueError("Expected a nonempty list of artist MBIDs")
    return sorted({str(UUID(mbid)) for mbid in content})


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["full", "subset"])
    parser.add_argument("--allowlist", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot", help="pin a dated upstream snapshot")
    source.add_argument("--offline", help="read a dated, signed snapshot from the cache")
    source.add_argument("--fixture-dir", type=Path, help="read a checksum-only local test fixture")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--scratch-dir", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")))
    args = parser.parse_args()
    if any(
        value and not re.fullmatch(DATE_PATTERN, value) for value in (args.snapshot, args.offline)
    ):
        parser.error("expected YYYYMMDD-HHMMSS")
    if args.offline and args.cache_dir is None:
        parser.error("--offline requires --cache-dir")
    return args


def main() -> int:
    args = arguments()
    signal.signal(signal.SIGTERM, cancelled)
    try:
        listed = allowlist(args.mode, args.allowlist)
        revision = hashlib.sha256("\n".join(listed).encode()).hexdigest() if listed else ""
        dsn = os.environ.get("RELATIONAL_DATABASE_URL")
        if not dsn:
            raise ValueError("Set RELATIONAL_DATABASE_URL to a direct destination session")
        directory = args.fixture_dir or (args.cache_dir / args.offline if args.offline else None)
        snapshot = None
        for attempt in range(1, 4):
            try:
                if snapshot is None:
                    snapshot = resolve(
                        args.snapshot or args.offline,
                        directory,
                        fixture=args.fixture_dir is not None,
                    )
                with psycopg.connect(
                    dsn,
                    autocommit=True,
                    connect_timeout=10,
                    application_name="catalog-relational-worker",
                ) as db:
                    publish(
                        db, snapshot, args.mode, listed, revision, args.scratch_dir, args.cache_dir
                    )
                return 0
            except (OSError, psycopg.OperationalError) as error:
                retry = (
                    isinstance(error, psycopg.OperationalError)
                    and (not error.sqlstate or error.sqlstate.startswith("08"))
                ) or transient_http_error(error)
                if attempt == 3 or not retry:
                    raise
                event("retry", attempt=attempt + 1, error=message(error))
                sleep(2 ** (attempt - 1))
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        EOFError,
        RuntimeError,
        tarfile.TarError,
        psycopg.Error,
        yaml.YAMLError,
    ) as error:
        event("fatal", error=message(error), sqlstate=getattr(error, "sqlstate", None))
    return 1
