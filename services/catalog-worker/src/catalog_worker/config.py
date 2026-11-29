"""Resolve worker arguments and environment settings before opening a connection."""

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .release import DEFAULT_RELEASE_WORKERS, MAX_RELEASE_WORKERS
from .source import DEFAULT_DUMP_BASE_URL

DEFAULT_BATCH_SIZE = 2_000
MAX_BATCH_SIZE = 10_000
LOAD_METHODS = ("json", "copy")


@dataclass(frozen=True)
class WorkerConfig:
    database_url: str = field(repr=False)
    mode: str
    allowlist: Path | None
    snapshot: str | None
    directory: Path | None
    batch_size: int
    dump_base_url: str
    cache_dir: Path | None
    release_workers: int
    load_method: str

    @classmethod
    def parse(cls, argv: Sequence[str], env: Mapping[str, str]) -> "WorkerConfig":
        parser = argparse.ArgumentParser(description="Import one dated MusicBrainz snapshot.")
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--snapshot", help="remote YYYYMMDD-HHMMSS (default: upstream LATEST)")
        source.add_argument(
            "--directory", type=Path, help="local dated directory with SHA256SUMS and archives"
        )
        parser.add_argument("--mode", required=True, choices=["subset", "full"])
        parser.add_argument("--allowlist", type=Path)
        parser.add_argument(
            "--cache-dir", type=Path, help="persistent directory for verified archives"
        )
        parser.add_argument(
            "--dump-base-url",
            default=DEFAULT_DUMP_BASE_URL,
            help="HTTPS root of the dated dump directories",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=DEFAULT_BATCH_SIZE,
            help="maximum entities per load (default: %(default)s)",
        )
        parser.add_argument(
            "--load-method",
            choices=LOAD_METHODS,
            default="json",
            help="PostgreSQL batch transport (default: %(default)s)",
        )
        parser.add_argument(
            "--release-workers",
            type=int,
            choices=range(1, MAX_RELEASE_WORKERS + 1),
            default=DEFAULT_RELEASE_WORKERS,
            help="release normalization processes (1 runs inline, default: %(default)s)",
        )
        args = parser.parse_args(argv)
        if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
            parser.error(f"--batch-size must be between 1 and {MAX_BATCH_SIZE}")
        base = urlsplit(args.dump_base_url)
        if (
            base.scheme != "https"
            or not base.hostname
            or base.username is not None
            or base.query
            or base.fragment
        ):
            parser.error(
                "--dump-base-url requires an HTTPS URL without credentials, query or fragment"
            )
        database_url = env.get("CATALOG_DATABASE_URL", "")
        if not database_url.strip():
            raise ValueError("Set CATALOG_DATABASE_URL to a direct or session connection")
        return cls(
            database_url,
            args.mode,
            args.allowlist,
            args.snapshot,
            args.directory,
            args.batch_size,
            args.dump_base_url.rstrip("/"),
            args.cache_dir,
            args.release_workers,
            args.load_method,
        )
