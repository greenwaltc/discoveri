"""Measure verified core archive decoding and scratch loading inside the worker image."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from psycopg import sql

from catalog_relational_worker import projection, scratch
from catalog_relational_worker.cli import allowlist
from catalog_relational_worker.source import checked_local, resolve

CGROUP = Path("/sys/fs/cgroup")


def cpu_seconds() -> float:
    stats = dict(line.split() for line in (CGROUP / "cpu.stat").read_text().splitlines())
    return int(stats["usage_usec"]) / 1_000_000


def project(source, listed):
    started = monotonic()
    projection.prepare(source, listed)
    setup_seconds = monotonic() - started
    exports = {}
    for group in projection.GROUPS:
        query = sql.SQL(
            "SELECT group_name, mbid, name, subtype, aliases, artwork_release_mbid, "
            "mbids, names, join_phrases FROM pg_temp.{}"
        ).format(sql.Identifier(group))
        started = monotonic()
        with source.cursor() as cursor:
            with cursor.copy(sql.SQL("COPY ({}) TO STDOUT").format(query)) as stream:
                for _ in stream:
                    pass
            count = cursor.rowcount
        seconds = monotonic() - started
        digest = hashlib.sha256()
        with source.cursor().copy(
            sql.SQL("COPY ({} ORDER BY mbid) TO STDOUT").format(query)
        ) as stream:
            for block in stream:
                digest.update(block)
        plan = source.execute(
            sql.SQL("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) {}").format(query)
        ).fetchone()[0]
        exports[group] = {"rows": count, "seconds": seconds, "sha256": digest.hexdigest()}
        print(json.dumps({"status": "plan", "group": group, "plan": plan}))
    return {"setup_seconds": setup_seconds, "exports": exports}


def benchmark(
    directory: Path, stage: str, fixture: bool, threads: int, listed: list[str], compact_track: bool
) -> None:
    started = monotonic()
    snapshot = resolve(None, directory, fixture=fixture)
    archive = checked_local(snapshot, directory)
    verification_seconds = monotonic() - started
    compressed_bytes = archive.stat().st_size

    with TemporaryDirectory(prefix="relational-bench-") as work:
        root = Path(work)
        if stage == "decode":
            cpu = cpu_seconds()
            started = monotonic()
            digest = hashlib.sha256()
            size = 0
            with scratch.decoded_archive(archive, threads) as stream:
                while block := stream.read(scratch.CHUNK):
                    digest.update(block)
                    size += len(block)
            result = {"decoded_bytes": size, "decoded_sha256": digest.hexdigest()}
        else:
            with scratch.server(root) as source:
                cpu = cpu_seconds()
                started = monotonic()
                counts = scratch.load(source, archive, root, decoder_threads=threads)
                result = {"rows_by_table": counts}
                if compact_track:
                    source.execute(
                        "CREATE UNLOGGED TABLE mb.compact_track AS SELECT recording, medium FROM mb.track"
                    )
                elapsed = monotonic() - started
                cpu_used = cpu_seconds() - cpu
                if stage == "projection":
                    result.update(project(source, listed))
                if stage == "tracks":
                    digest = hashlib.sha256()
                    with source.cursor().copy(
                        "COPY (SELECT recording, medium FROM mb.track ORDER BY 1, 2) TO STDOUT"
                    ) as stream:
                        for block in stream:
                            digest.update(block)
                    (size,) = source.execute(
                        "SELECT pg_relation_size('mb.track') + "
                        "COALESCE(pg_relation_size(to_regclass('mb.compact_track')), 0)"
                    ).fetchone()
                    result.update(track_bytes=size, track_sha256=digest.hexdigest())
        if stage == "decode":
            elapsed = monotonic() - started
            cpu_used = cpu_seconds() - cpu

    print(
        json.dumps(
            {
                "status": "benchmark",
                "stage": stage,
                "decoder_threads": threads,
                "snapshot": snapshot.date,
                "archive_sha256": snapshot.digest,
                "compressed_bytes": compressed_bytes,
                "verification_seconds": round(verification_seconds, 3),
                "elapsed_seconds": round(elapsed, 3),
                "compressed_mib_per_second": round(compressed_bytes / (1024**2 * elapsed), 2),
                "cpu_seconds": round(cpu_used, 3),
                "container_peak_bytes": int((CGROUP / "memory.peak").read_text()),
                **result,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("stage", choices=["decode", "load", "projection", "tracks"])
    parser.add_argument("--fixture", action="store_true", help="use a checksum-only test archive")
    parser.add_argument(
        "--threads", type=int, choices=[0, 1, 2, 4], default=0,
        help="pass 0 for the Python bzip2 control",
    )
    parser.add_argument("--allowlist", type=Path)
    parser.add_argument("--compact-track", action="store_true")
    arguments = parser.parse_args()
    if arguments.threads and shutil.which("lbzip2") is None:
        parser.error("lbzip2 is required for native decoder trials")
    listed = allowlist("subset" if arguments.allowlist else "full", arguments.allowlist)
    benchmark(
        arguments.directory, arguments.stage, arguments.fixture, arguments.threads, listed,
        arguments.compact_track,
    )
