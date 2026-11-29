"""Compare warm-cache import and search timing in disposable Supabase projects."""

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/integration"))
from check_relational_import import (
    IMAGE,
    Local,
    container,
    fingerprint,
    hits,
    migrations,
    run,
)

QUERIES = (
    "The",
    "Love",
    "Live",
    "Radio",
    "Bach",
    "Miles Davis",
    "Space",
    "Muse",
    "Piaon",
    "夜",
    "Ra",
    "01",
    "Sound",
    "Africa",
    "Dance",
    "Night",
    "Blue",
    "New",
    "You",
    "Days",
)


def measured_search(status, seconds, exercise=None):
    ending = Event()
    started = time.monotonic()

    def client(query):
        durations = []
        errors = 0
        while not ending.is_set():
            before = time.monotonic()
            try:
                hits(status, query)
            except OSError:
                errors += 1
            else:
                durations.append((time.monotonic() - before) * 1000)
            ending.wait(0.035)
        return durations, errors

    with ThreadPoolExecutor(max_workers=len(QUERIES)) as pool:
        users = [pool.submit(client, q) for q in QUERIES]
        try:
            if exercise is None:
                time.sleep(seconds)
            else:
                exercise()
        finally:
            ending.set()
        durations, failed = zip(*(user.result() for user in users), strict=True)
    samples = sorted(t for user_times in durations for t in user_times)
    return {
        "p95_ms": samples[(95 * len(samples) + 99) // 100 - 1] if samples else None,
        "successes": len(samples),
        "errors": sum(failed),
        "seconds": time.monotonic() - started,
    }


def benchmark(work, rounds):
    inputs = work
    date = min((inputs / "core").iterdir()).name
    modes = {"json": 57520, "core": 57530, "partitioned": 57540}
    suffix = uuid4().hex[:8]
    work = inputs / ("run-" + suffix)
    work.mkdir()
    print(f"Benchmark artifacts at {work}", flush=True)
    projects = {
        name: Local(
            work / (name + "-db"),
            work / "unused",
            f"relational-bench-{name}-{suffix}",
            port,
        )
        for name, port in modes.items()
    }
    variant = projects["partitioned"].state / "supabase/migrations"
    migrations(ROOT / "supabase/migrations", variant)
    log = work / "results.jsonl"
    json_image = "discoveri-catalog-json-parity:local"
    run(
        "docker", "build", "-t", IMAGE, str(ROOT / "services/catalog-relational-worker")
    )
    run("docker", "build", "-t", json_image, str(ROOT / "services/catalog-worker"))

    def trial(kind, status, attempt):
        project = projects[kind]
        relational = kind != "json"
        category = "core" if relational else "json"
        # New logical snapshot IDs make reuse of the input bytes exercise an actual rebuild.
        directory = work / kind / f"202612{attempt + 1:02d}-000000"
        directory.mkdir(parents=True)
        for file in (inputs / category / date).iterdir():
            (directory / file.name).hardlink_to(file)
        image = IMAGE if relational else json_image
        with psycopg.connect(status["DB_URL"], autocommit=True) as db:
            (lsn,) = db.execute("SELECT pg_current_wal_insert_lsn()::text").fetchone()
            elapsed = None

            def refresh():
                nonlocal elapsed
                start = time.monotonic()
                result = container(
                    project,
                    status,
                    image,
                    "full",
                    directory,
                    relational,
                    capture=True,
                    memory="3g",
                )
                elapsed = time.monotonic() - start
                (work / f"{kind}-{attempt}.log").write_text(result.stdout)
                return result

            steady = measured_search(status, 3) if attempt >= 2 else None
            contention = measured_search(status, 0, refresh) if attempt >= 2 else None
            if contention is None:
                refresh()
            data_size, wal = db.execute(
                "SELECT pg_database_size(current_database()), "
                "pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s::pg_lsn)::bigint",
                (lsn,),
            ).fetchone()
            sample = {
                "kind": kind,
                "attempt": attempt,
                "import_seconds": elapsed,
                "wal_bytes": wal,
                "database_post_publish_bytes": data_size,
                "compressed_bytes": sum(
                    p.stat().st_size for p in directory.glob("*.tar.*")
                ),
                "steady_search": steady,
                "import_search": contention,
                "fingerprints": fingerprint(db),
            }
            if kind == "partitioned":
                sample["build_seconds"], sample["attach_seconds"] = db.execute("""
                    SELECT extract(epoch FROM attach_started - build_started)::float,
                           extract(epoch FROM attach_finished - attach_started)::float
                    FROM catalog_relational_build.trials ORDER BY generation_id DESC LIMIT 1
                """).fetchone()
            with log.open("a") as stream:
                stream.write(json.dumps(sample) + "\n")
            print(json.dumps(sample), flush=True)
            # Match retention across variants. The disposable projects are removed at the end.
            return sample

    try:
        statuses = {kind: project.database() for kind, project in projects.items()}
        samples = []
        for attempt in range(rounds + 2):
            order = tuple(projects)
            if attempt % 2:
                order = order[::-1]
            current = [trial(name, statuses[name], attempt) for name in order]
            assert all(
                row["fingerprints"] == current[0]["fingerprints"] for row in current
            )
            if attempt >= 2:
                samples.extend(current)
        for kind in projects:
            seconds = [r["import_seconds"] for r in samples if r["kind"] == kind]
            print(
                f"{kind}: median {statistics.median(seconds):.2f} s, range {min(seconds):.2f}–{max(seconds):.2f} s"
            )
    finally:
        for project in projects.values():
            if (project.state / "supabase/config.toml").exists():
                run(*project.supabase, "stop", "--no-backup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("--rounds", type=int, default=3, choices=range(1, 20))
    args = parser.parse_args()
    benchmark(args.sample.resolve(), args.rounds)
