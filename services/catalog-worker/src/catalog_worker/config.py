"""Resolve worker arguments and environment settings before opening a connection."""

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class WorkerConfig:
    database_url: str = field(repr=False)
    mode: str
    allowlist: Path | None
    snapshot: str | None
    directory: Path | None
    batch_size: int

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
            "--batch-size",
            type=int,
            default=500,
            help="maximum entities per load (default: %(default)s)",
        )
        args = parser.parse_args(argv)
        if not 1 <= args.batch_size <= 10_000:
            parser.error("--batch-size must be between 1 and 10000")
        database_url = env.get("CATALOG_DATABASE_URL", "")
        if not database_url.strip():
            raise ValueError("Set CATALOG_DATABASE_URL to a direct or session connection")
        return cls(
            database_url, args.mode, args.allowlist, args.snapshot, args.directory, args.batch_size
        )
