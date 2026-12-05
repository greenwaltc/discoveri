"""Stage a verified MetaBrainz canonical archive without switching search."""

import argparse
import os
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

import psycopg
from psycopg import sql

from .reporting import event, message
from .source import DATE_PATTERN
from .transfer import download, matches

BASE = "https://data.metabrainz.org/pub/musicbrainz/canonical_data"
MEMBERS = {
    "canonical_recording_redirect.csv": (
        "canonical_recording_input",
        b"recording_mbid,canonical_recording_mbid,canonical_release_mbid",
    ),
    "canonical_release_redirect.csv": (
        "canonical_release_input",
        b"release_mbid,canonical_release_mbid,release_group_mbid",
    ),
}


def copy_redirects(db: psycopg.Connection, archive: Path) -> None:
    seen = set()
    with subprocess.Popen(["zstd", "-dc", "--", str(archive)], stdout=subprocess.PIPE) as decoder:
        assert decoder.stdout is not None
        try:
            with tarfile.open(fileobj=decoder.stdout, mode="r|") as tar:
                for member in tar:
                    name = PurePosixPath(member.name).name
                    if name not in MEMBERS:
                        continue
                    if not member.isfile() or name in seen:
                        raise ValueError(f"Unexpected canonical archive member {name}")
                    source = tar.extractfile(member)
                    assert source is not None
                    table, header = MEMBERS[name]
                    with source:
                        if source.readline(256).rstrip(b"\r\n") != header:
                            raise ValueError(f"Unexpected column layout in {name}")
                        with db.cursor().copy(
                            sql.SQL("COPY pg_temp.{} FROM STDIN WITH (FORMAT csv)").format(
                                sql.Identifier(table)
                            )
                        ) as copy:
                            while chunk := source.read(1024 * 1024):
                                copy.write(chunk)
                    seen.add(name)
            # Consume footer bytes and require the decoder to finish successfully.
            while decoder.stdout.read(64 * 1024):
                pass
        except BaseException:
            decoder.terminate()
            raise
        if decoder.wait() or seen != MEMBERS.keys():
            raise ValueError("Incomplete canonical redirect archive")


def stage(db: psycopg.Connection, generation: int, core_digest: str, digest: str, archive: Path) -> dict:
    if not matches(archive, digest):
        raise ValueError("Canonical archive SHA-256 mismatch")
    with db.transaction():
        db.execute("SET LOCAL ROLE catalog_worker")
        db.execute("SELECT ingestion.open_canonical_stage()")
        prior = db.execute(
            "SELECT ingestion.check_canonical_source(%s, %s, %s)", (generation, core_digest, digest)
        ).fetchone()
        if prior and prior[0] is not None:
            return prior[0]
        copy_redirects(db, archive)
        result = db.execute(
            "SELECT ingestion.finish_canonical_stage(%s, %s, %s, %s)",
            (generation, core_digest, digest, archive.name),
        ).fetchone()
        assert result is not None
        return result[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path, help="local canonical .tar.zst")
    source.add_argument("--download", help="pinned YYYYMMDD-HHMMSS canonical dump")
    parser.add_argument("--cache-dir", type=Path, default=Path(".local/musicbrainz-canonical"))
    parser.add_argument("--generation", required=True, type=int)
    parser.add_argument("--core-digest", required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.generation < 1 or not all(
        re.fullmatch(r"[0-9a-f]{64}", digest) for digest in (args.core_digest, args.sha256)
    ):
        parser.error("Supply a positive generation and two lowercase SHA-256 digests")
    if args.download and not re.fullmatch(DATE_PATTERN, args.download):
        parser.error("Expected YYYYMMDD-HHMMSS")
    try:
        archive = args.archive
        if archive is None:
            name = f"musicbrainz-canonical-dump-{args.download}"
            archive = args.cache_dir / f"{name}.tar.zst"
            args.cache_dir.mkdir(parents=True, exist_ok=True)
            if not archive.exists():
                download(f"{BASE}/{name}/{archive.name}", archive, args.sha256)
        dsn = os.environ.get("RELATIONAL_DATABASE_URL")
        if not dsn:
            raise ValueError("Set RELATIONAL_DATABASE_URL for the destination catalog worker")
        event("canonical_staging", generation=args.generation)
        with psycopg.connect(dsn, autocommit=True, connect_timeout=10) as db:
            result = stage(db, args.generation, args.core_digest, args.sha256, archive)
        event("canonical_audited", generation=args.generation, revision=result["id"],
              valid=result["valid"], audit=result["audit"])
        return 0 if result["valid"] else 1
    except (OSError, ValueError, tarfile.TarError, psycopg.Error) as error:
        event("fatal", error_type=type(error).__name__, error=message(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
