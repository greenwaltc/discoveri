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
from .release_context import backfill_active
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
    parser.add_argument("--canonical-archive", type=Path)
    parser.add_argument("--canonical-sha256")
    parser.add_argument("--scratch-dir", type=Path, default=Path(os.environ.get("TMPDIR", "/tmp")))
    parser.add_argument("--generation", type=int, help="recover a specific candidate")
    parser.add_argument("--backfill-release-context", "--stage-release-context", type=int,
                        metavar="GENERATION", help="prepare and select ranking for the pinned active catalog")
    parser.add_argument("--adopt-counts", type=int, nargs=3, metavar=("ARTISTS", "ALBUMS", "SONGS"))
    parser.add_argument("--inspect", action="store_true", help="check recovery eligibility")
    parser.add_argument("--minimum-available-memory-mib", type=int, default=0)
    args = parser.parse_args()
    if bool(args.canonical_archive) != bool(args.canonical_sha256) or (
        args.canonical_sha256 and not re.fullmatch(r"[a-f0-9]{64}", args.canonical_sha256)
    ):
        parser.error("Supply a canonical archive and its lowercase SHA-256 together")
    if args.canonical_archive and (args.backfill_release_context or args.adopt_counts or args.inspect):
        parser.error("Canonical archives apply to full or subset refreshes")
    if args.adopt_counts and (
        args.mode != "full"
        or args.generation is None
        or args.inspect
        or any(count < 1 for count in args.adopt_counts)
    ):
        parser.error("--adopt-counts requires full mode, a generation and positive expected totals")
    if args.minimum_available_memory_mib < 0:
        parser.error("--minimum-available-memory-mib must be nonnegative")
    if args.backfill_release_context is not None and (
        args.backfill_release_context < 1 or not (args.offline or args.fixture_dir)
        or args.generation is not None or args.inspect or args.adopt_counts
    ):
        parser.error("backfilling release context requires a positive active generation and pinned source")
    if (args.inspect and args.generation is None) or (
        args.generation is not None and (args.generation < 1 or not args.offline)
    ):
        parser.error("recovery needs a positive --generation and a signed --offline snapshot")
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
        scope = [*listed, args.canonical_sha256] if listed and args.canonical_sha256 else listed
        revision = hashlib.sha256("\n".join(scope).encode()).hexdigest() if scope else ""
        redirects = (args.canonical_archive, args.canonical_sha256) if args.canonical_archive else None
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
                    if args.backfill_release_context is not None:
                        backfill_active(
                            db, args.backfill_release_context, snapshot, args.mode, listed, revision,
                            args.scratch_dir, args.cache_dir, args.minimum_available_memory_mib,
                        )
                    else:
                        publish(
                            db,
                            snapshot,
                            args.mode,
                            listed,
                            revision,
                            args.scratch_dir,
                            args.cache_dir,
                            requested=args.generation,
                            inspect=args.inspect,
                            adopt_counts=args.adopt_counts,
                            minimum_available_memory_mib=args.minimum_available_memory_mib,
                            redirects=redirects,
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
