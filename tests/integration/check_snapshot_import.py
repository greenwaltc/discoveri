"""Run the worker and anonymous HTTP searches in a disposable local Supabase project."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

import psycopg
from check_ranked_cases import check_ranked_cases
from worker_image import import_in_container, worker_image

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/musicbrainz"
API_ONLY = "studio,storage-api,realtime,imgproxy,inbucket,edge-runtime,logflare,vector,supavisor,postgres-meta"


def pack(source: Path, destination: Path) -> Path:
    subprocess.run(
        [sys.executable, FIXTURES / "pack.py", source, destination], check=True
    )
    return destination


def check_container_import(
    work: Path,
    db: psycopg.Connection,
    db_url: str,
    first: Path,
    second: Path,
    hits: Callable[[str, str], list[dict]],
) -> None:
    """Publish from the image, then prove a valid archive can still fail catalog validation."""
    partial = work / "omitted-recordings" / second.name
    shutil.copytree(FIXTURES / second.name, partial)
    # Keep both editions of Night Signals. Omitting standalone recordings leaves one of three songs.
    (partial / "recording.jsonl").write_bytes(b"")
    reduced = pack(partial, work / "repacked" / second.name)

    with worker_image(ROOT / "services/catalog-worker", work.name) as image:
        run = import_in_container(
            image, work.name, db_url, first, "--load-method", "copy", "--batch-size", "2"
        )
        assert run.returncode == 0, run.stderr
        events = [json.loads(line) for line in run.stdout.splitlines()]
        load = next(e for e in events if e["status"] == "loading_database")
        assert load["load_method"] == "copy" and load["batch_size"] == 2
        assert next(e for e in events if e["status"] == "database_load_complete")["batches_loaded"] == 4
        assert [(e["archive"], e["decoder"]) for e in events if e["status"] == "archive_decoder"] == [
            ("release.tar.xz", "xz")
        ]
        assert [e["workers"] for e in events if e["status"] == "release_normalization"] == [2]
        published = events[-1]
        assert published["status"] == "published"
        assert published["elapsed_seconds"] >= 0
        stages = [event["status"] for event in events]
        assert (
            stages.index("archive_complete")
            < stages.index("song_dedup_started")
            < stages.index("song_dedup_complete")
            < stages.index("loading_database")
            < stages.index("database_load_complete")
            < stages.index("preparing")
            < stages.index("prepared")
            < stages.index("publishing")
            < stages.index("published")
        )
        assert published["counts"]["songs"] == {
            "input": 4,
            "included": 4,
            "emitted": 3,
            "rejected": 0,
        }
        released = hits("Night Signals", "songs")
        assert [song["mbid"] for song in released] == [
            "10000000-0000-4000-8000-00000000000c"
        ]
        assert (
            released[0]["artwork_release_mbid"]
            == "10000000-0000-4000-8000-00000000001e"
        )
        assert released[0]["artist_credit"] == "Écho 夜 feat. Guest & Visitor"
        assert hits("Echo Chamber", "albums")[0]["subtype"] == "EP"
        assert hits("月灯", "artists")[0]["display_name"] == "Écho 夜"
        assert [hit["display_name"] for hit in hits("lif", "artists")] == ["Écho 夜"]

        rejected = import_in_container(image, work.name, db_url, reduced)
        assert (
            rejected.returncode != 0
            and "Count for songs fell by more than 20 percent" in rejected.stderr
        ), rejected.stderr
        failure = json.loads(rejected.stdout.splitlines()[-1])
        assert failure["status"] == "import_failed" and failure["phase"] == "preparing"
        assert failure["sqlstate"] == "P0001"
        assert db.execute(
            "SELECT report->>'phase' FROM ingestion.runs WHERE id = %s AND status = 'failed'",
            (failure["generation"],),
        ).fetchone() == ("preparing",)
        assert not db.execute("""
            SELECT 1 FROM catalog.short_prefix_winners AS p
            JOIN ingestion.runs AS r ON r.id = p.generation_id
            WHERE r.status = 'failed'
        """).fetchone()
        assert db.execute(
            "SELECT generation_id FROM catalog.active_generation"
        ).fetchone() == (published["generation"],)
        assert (
            hits("Copper Bell", "songs")[0]["mbid"]
            == "10000000-0000-4000-8000-00000000000a"
        )


def exercise(work: Path, status: dict) -> None:
    a, b = (
        pack(FIXTURES / date, work / "archives" / date)
        for date in ("20260101-000000", "20260108-000000")
    )

    env = {**os.environ, "CATALOG_DATABASE_URL": status["DB_URL"], "TMPDIR": str(work)}
    worker = Path(sys.executable).with_name("catalog-worker")

    def cmd(directory: Path, mode: str = "subset") -> list:
        args = [worker, "--directory", directory, "--mode", mode, "--batch-size", "1"]
        if mode == "subset":
            args.extend(["--allowlist", FIXTURES / "artists.yaml"])
        return args

    def run(directory: Path, mode: str = "subset", error: str | None = None) -> dict:
        p = subprocess.run(
            cmd(directory, mode),
            check=False,
            env=env,
            text=True,
            capture_output=True,
            timeout=60,
        )
        if error:
            assert p.returncode and error in p.stderr, p.stderr
            return {}
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout.splitlines()[-1])

    http = build_opener(ProxyHandler({}))

    def hits(query: str, group: str) -> list[dict]:
        req = Request(
            status["API_URL"] + "/rest/v1/rpc/search_catalog_v1",
            json.dumps({"query_text": query}).encode(),
            {"apikey": status["PUBLISHABLE_KEY"], "Content-Type": "application/json"},
        )
        with http.open(req, timeout=10) as response:
            return [
                hit
                for hit in json.load(response)["results"]
                if hit["type"] + "s" == group
            ]

    with psycopg.connect(status["DB_URL"], autocommit=True) as db:
        check_ranked_cases(db)
        check_container_import(work, db, status["DB_URL"], a, b, hits)
        first = run(a)["generation"]
        assert hits("月灯", "artists")[0]["display_name"] == "Écho 夜"
        assert [hit["display_name"] for hit in hits("lif", "artists")] == ["Écho 夜"]
        night = hits("Night Signals", "songs")
        assert (
            len(night) == 1
            and night[0]["artist_credit"] == "Écho 夜 feat. Guest & Visitor"
        )
        assert hits("Echo Chamber", "albums")[0]["subtype"] == "EP"
        assert not hits("Short Wave", "albums") and not hits("Visitor Solo", "songs")
        mirror = work / "copy" / a.name
        shutil.copytree(a, mirror)
        assert run(mirror)["status"] == "already_published"

        # Stop the real CLI while its preparation transaction is blocked on the index table.
        with db.transaction():
            db.execute("LOCK catalog.search_documents IN SHARE MODE")
            with subprocess.Popen(cmd(b), env=env, stdout=subprocess.DEVNULL) as p:
                try:
                    for _ in range(100):
                        blocked = db.execute("""
                            SELECT EXISTS (SELECT FROM pg_stat_activity
                                WHERE application_name = 'catalog-worker'
                                  AND wait_event_type = 'Lock' AND query LIKE '%ingestion.prepare%')
                        """).fetchone()
                        if blocked and blocked[0]:
                            break
                        db.execute("SELECT pg_stat_clear_snapshot()")
                        time.sleep(0.05)
                    else:
                        raise AssertionError(
                            "Worker did not reach candidate preparation"
                        )
                    assert hits("Copper Bell", "songs") and not hits(
                        "Tidal Pool", "songs"
                    )
                    assert [hit["display_name"] for hit in hits("lif", "artists")] == [
                        "Écho 夜"
                    ]
                    run(b, error="Another snapshot import")
                finally:
                    p.kill()

        archive = b / "release.tar.xz"
        good = archive.read_bytes()
        archive.write_bytes(good[:-12])
        run(b, error="SHA-256 mismatch")
        assert hits("Copper Bell", "songs")
        archive.write_bytes(good)

        incomplete = work / "incomplete" / b.name
        shutil.copytree(FIXTURES / b.name, incomplete)
        artists = incomplete / "artist.jsonl"
        artists.write_text(artists.read_text().splitlines()[0] + "\n")
        broken = work / "missing-credit" / b.name
        pack(incomplete, broken)
        run(broken, error="Missing listed or credited artists")
        assert hits("Copper Bell", "songs")

        with psycopg.connect(status["DB_URL"]) as reader:
            reader.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            reader.execute("SET LOCAL ROLE anon")
            query = """SELECT public.search_catalog_v1('"lif"')"""
            original = reader.execute(query).fetchone()
            second = run(b)["generation"]
            assert original and reader.execute(query).fetchone() == original
        assert [hit["display_name"] for hit in hits("lif", "artists")] == ["Lunar Echo"]
        assert hits("月灯", "artists")[0]["display_name"] == "Lunar Echo"
        assert hits("Tidal Pool", "songs") and not hits("Copper Bell", "songs")
        assert not hits("Orchid", "artists")
        assert run(b)["generation"] == second

        full = run(b, "full")["generation"]
        assert hits("Orchid Solo", "songs") and hits("Visitor Solo", "songs")
        db.execute("SELECT ingestion.rollback(%s, %s)", (full, first))
        assert [hit["display_name"] for hit in hits("lif", "artists")] == ["Écho 夜"]
        assert hits("Copper Bell", "songs") and not hits("Tidal Pool", "songs")
        assert run(b, "full")["status"] == "already_published"
        assert hits("Copper Bell", "songs")
        db.execute(
            "UPDATE catalog.generations SET displaced_at = now() - interval '49 hours' WHERE id = %s",
            (full,),
        )
        prefix_generations = """
            SELECT DISTINCT generation_id FROM catalog.short_prefix_winners WHERE prefix = 'lif'
        """
        before_expiry = {row[0] for row in db.execute(prefix_generations)}
        assert {first, second, full} <= before_expiry
        expired = {r[0] for r in db.execute("SELECT ingestion.expire()")}
        assert full in expired and first not in expired and second not in expired
        assert {
            row[0] for row in db.execute(prefix_generations)
        } == before_expiry - expired
        assert hits("Copper Bell", "songs")
        assert (
            db.execute(
                "SELECT count(*) FROM ingestion.runs WHERE mode = 'subset' AND status = 'failed'"
            ).fetchone()[0]
            == 3
        )


def main() -> None:
    port_base = int(os.environ.get("DISCOVERI_TEST_PORT_BASE", "56320"))
    if not 1 <= port_base <= 65533:
        raise ValueError(
            "DISCOVERI_TEST_PORT_BASE must allow three consecutive TCP ports"
        )
    with (ROOT / "supabase/config.toml").open("rb") as config:
        postgres_major = tomllib.load(config)["db"]["major_version"]
    with tempfile.TemporaryDirectory(prefix="discoveri-import-test-") as temp:
        work = Path(temp)
        project = work / "supabase"
        project.mkdir()
        shutil.copytree(ROOT / "supabase/migrations", project / "migrations")
        shutil.copytree(ROOT / "supabase/tests", project / "tests")
        shutil.copy(ROOT / "supabase/seed.sql", project)
        (project / "config.toml").write_text(
            f'project_id = "{work.name}"\n[api]\nport = {port_base + 1}\n'
            f"[db]\nport = {port_base + 2}\nshadow_port = {port_base}\nmajor_version = {postgres_major}\n"
            "[local_smtp]\nenabled = false\n"
        )
        cli = ["supabase", "--workdir", str(work)]
        try:
            subprocess.run(
                [*cli, "start", "-x", API_ONLY], check=True, stdout=subprocess.DEVNULL
            )
            status = json.loads(subprocess.check_output([*cli, "status", "-o", "json"]))
            subprocess.run([*cli, "test", "db", "supabase/tests"], check=True)
            subprocess.run(
                [sys.executable, ROOT / "tests/integration/check_local_search.py"],
                cwd=work,
                check=True,
            )
            if "--kind" in sys.argv[1:]:
                subprocess.run(
                    [
                        sys.executable,
                        ROOT / "scripts/dev/check_worker_cluster.py",
                        work,
                    ],
                    env={**os.environ, "CATALOG_DATABASE_URL": status["DB_URL"]},
                    check=True,
                )
            else:
                exercise(work, status)
        finally:
            subprocess.run(
                [*cli, "stop", "--no-backup"], check=True, stdout=subprocess.DEVNULL
            )
    print("Snapshot import integration checks passed.")


if __name__ == "__main__":
    main()
