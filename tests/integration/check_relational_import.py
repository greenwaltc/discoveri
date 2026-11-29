"""Run paired imports on separate disposable Supabase projects."""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path
from subprocess import run as process
from urllib.request import Request, urlopen

import psycopg
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/dev"))
sys.path.insert(0, str(ROOT / "tests/performance"))
from relational_cluster import EXPIRY, IMAGE, Local, output, run
from relational_index_experiment import migrations

DATES = ("20260101-000000", "20260108-000000")
ALLOWLIST = ROOT / "tests/fixtures/musicbrainz/artists.yaml"


def hits(stack, query):
    request = Request(
        stack["API_URL"] + "/rest/v1/rpc/search_catalog_v1",
        data=json.dumps({"query_text": query}).encode(),
        headers={
            "apikey": stack.get("PUBLISHABLE_KEY") or stack["ANON_KEY"],
            "Content-Type": "application/json",
        },
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def fixtures(work):
    run(
        sys.executable,
        str(ROOT / "tests/fixtures/musicbrainz-relational/pack.py"),
        str(work),
    )
    for date in DATES:
        run(
            sys.executable,
            str(ROOT / "tests/fixtures/musicbrainz/pack.py"),
            str(work / "json" / date),
            str(work / "packed" / date),
        )


def active(db):
    return db.execute("SELECT generation_id FROM catalog.active_generation").fetchone()[
        0
    ]


def fingerprint(db):
    generation = active(db)
    checks = {
        "entities": "group_name, mbid",
        "artist_credits": "group_name, entity_mbid, position",
        "search_documents": "group_name, mbid",
        "search_keys": "group_name, mbid, search_key",
        "short_prefix_winners": "prefix, position",
    }
    out = {}
    for table, keys in checks.items():
        digest = hashlib.sha256()
        with db.cursor().copy(
            f"COPY (SELECT to_jsonb(r) - 'generation_id' FROM catalog.{table} AS r "
            f"WHERE generation_id = %s ORDER BY {keys}) TO STDOUT",
            (generation,),
        ) as copy:
            for block in copy:
                digest.update(block)
        out[table] = digest.hexdigest()
    return out


def container(
    local,
    status,
    image,
    mode,
    directory,
    relational=True,
    expected_error=None,
    *,
    capture=False,
    memory=None,
):
    dsn = make_conninfo(status["DB_URL"], host=f"supabase_db_{local.name}", port=5432)
    variable = "RELATIONAL_DATABASE_URL" if relational else "CATALOG_DATABASE_URL"
    flags = [
        "--mode",
        mode,
        "--fixture-dir" if relational else "--directory",
        f"/data/{directory.name}",
    ]
    args = [
        "docker",
        "run",
        "--rm",
        "--network",
        f"supabase_network_{local.name}",
        "-e",
        variable,
        "-v",
        f"{directory.parent}:/data:ro",
    ]
    if memory:
        args += ["--memory", memory]
    if mode == "subset":
        flags += ["--allowlist", "/fixture-artists.yaml"]
        args += ["-v", f"{ALLOWLIST}:/fixture-artists.yaml:ro"]
    result = process(
        [*args, image, *flags],
        env={**os.environ, variable: dsn},
        text=True,
        check=expected_error is None,
        capture_output=capture or expected_error is not None,
    )
    if expected_error is not None:
        assert result.returncode == 1 and expected_error in result.stdout, result.stdout
    return result


def changed_archive(source, target, case):
    target.mkdir(parents=True, exist_ok=True)
    archive = target / "mbdump.tar.bz2"
    with (
        tarfile.open(source / archive.name, "r:bz2") as original,
        tarfile.open(archive, "w:bz2") as modified,
    ):
        for member in reversed(original.getmembers()):
            if case == "missing" and member.name == "mbdump/recording":
                continue
            contents = original.extractfile(member).read()
            if case == "schema" and member.name == "SCHEMA_SEQUENCE":
                contents = b"999\n"
            if case == "empty" and member.name == "mbdump/release_group":
                contents = b""
            member.size = len(contents)
            modified.addfile(member, io.BytesIO(contents))
    if case == "truncated":
        archive.write_bytes(archive.read_bytes()[:-10])
    (target / "SHA256SUMS").write_text(
        f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"
    )


def check_failures(local, status, db, work):
    date = DATES[1]
    previous = active(db)
    bad = work / "bad" / date
    for case, error in (
        ("missing", "missing=['mbdump/recording']"),
        ("schema", "Unsupported MusicBrainz schema sequence"),
        ("truncated", "end-of-stream marker"),
        ("empty", "Empty or unexpected document count"),
    ):
        changed_archive(work / "core" / date, bad, case)
        container(local, status, IMAGE, "subset", bad, expected_error=error)
        assert active(db) == previous
        assert hits(status, "Copper Bell")["results"]
    db.execute("SELECT pg_advisory_lock(1835102825, 1)")
    try:
        container(
            local,
            status,
            IMAGE,
            "subset",
            bad,
            expected_error="Another snapshot import is running",
        )
    finally:
        db.execute("SELECT pg_advisory_unlock(1835102825, 1)")


def check_scratch(work):
    archive = work / "core" / DATES[0] / "mbdump.tar.bz2"
    run(
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "-v",
        f"{archive}:/sample.tar.bz2:ro",
        "--entrypoint",
        "/worker/.venv/bin/python",
        IMAGE,
        "-c",
        """
from pathlib import Path
from tempfile import TemporaryDirectory
from catalog_relational_worker import scratch

with TemporaryDirectory() as directory:
    root = Path(directory)
    with scratch.server(root) as database:
        scratch.load(database, Path('/sample.tar.bz2'), root)
        assert database.execute("SELECT comment, type FROM mb.artist ORDER BY id LIMIT 1").fetchone() == (
            chr(9) + chr(92) + chr(10), None,
        )
        assert database.execute("SELECT name FROM mb.medium LIMIT 1").fetchone() == ('',)
    assert not (root / "pg/postmaster.pid").exists()
assert not root.exists()
""",
    )


def compare(relational, json_local, rel_status, json_status, root, kind):
    run(
        "docker",
        "build",
        "-t",
        "discoveri-catalog-json-parity:local",
        str(ROOT / "services/catalog-worker"),
    )
    if kind:
        relational.setup()
        shutil.copytree(root / "core", relational.cache / "fixtures")
        for stage in ("staging", "production"):
            rendered = output(
                "kustomize",
                "build",
                str(ROOT / "deploy/kubernetes/relational-overlays" / stage),
            )
            run(
                *relational.kube,
                "apply",
                "--dry-run=server",
                "--validate=strict",
                "-f",
                "-",
                data=rendered,
            )
    else:
        run(
            "docker",
            "build",
            "-t",
            IMAGE,
            str(ROOT / "services/catalog-relational-worker"),
        )
        run("docker", "run", "--rm", IMAGE, "--help")
        check_scratch(root)
    with (
        psycopg.connect(rel_status["DB_URL"], autocommit=True) as rel,
        psycopg.connect(json_status["DB_URL"], autocommit=True) as legacy,
    ):
        assert hits(rel_status, "Copper Bell") == {"results": []}
        for mode, date in (
            ("subset", DATES[0]),
            ("subset", DATES[1]),
            ("full", DATES[1]),
        ):
            if kind:
                args = ["--mode", mode, "--fixture-dir", f"/cache/fixtures/{date}"]
                if mode == "subset":
                    args += ["--allowlist", "/cache/artists.yaml"]
                    shutil.copyfile(ALLOWLIST, relational.cache / "artists.yaml")
                ref = relational.create_job(args)
                names = output(
                    *relational.kube,
                    "get",
                    "jobs",
                    "-l",
                    "app.kubernetes.io/name=catalog-relational-refresh",
                    "-o",
                    "name",
                ).splitlines()
                assert ref in names
                relational.wait(ref)
            else:
                source = root / "core" / date
                if mode == "subset" and date == DATES[1]:
                    reordered = root / "reordered" / date
                    changed_archive(source, reordered, "reordered")
                    source = reordered
                container(relational, rel_status, IMAGE, mode, source)
            container(
                json_local,
                json_status,
                "discoveri-catalog-json-parity:local",
                mode,
                root / "packed" / date,
                relational=False,
            )
            assert fingerprint(rel) == fingerprint(legacy), (date, mode)
            for query in (
                "Copper Bell",
                "Echo Chamber",
                "Ni",
                "月灯",
                "Visitor Solo",
                "Orchid",
                "Hidden Pregap",
                "Data Session",
            ):
                assert hits(rel_status, query) == hits(json_status, query), (
                    date,
                    mode,
                    query,
                )
            if mode == "subset" and date == DATES[0]:
                first = active(rel)
                if not kind:
                    check_failures(relational, rel_status, rel, root)
            elif mode == "subset":
                second = active(rel)

        full = active(rel)
        if kind:
            expiry = relational.create_job(cron=EXPIRY)
            relational.wait(expiry)
            rows = output(*relational.kube, "logs", expiry).splitlines()
            assert any(
                json.loads(row)["status"] == "catalog_maintenance" for row in rows
            )
        rel.execute("SELECT ingestion.rollback(%s, %s)", (full, second))
        rel.execute("SELECT ingestion.rollback(%s, %s)", (second, first))
        assert hits(rel_status, "Copper Bell")["results"]
        assert not hits(rel_status, "Tidal Pool")["results"]
        (root / "core" / DATES[1] / "mbdump.tar.bz2").unlink()
        # A replay after rollback uses only metadata even when the source archive is gone.
        container(relational, rel_status, IMAGE, "full", root / "core" / DATES[1])
        assert active(rel) == first
        # Same date and mode with another source format is a distinct logical input.
        container(
            relational,
            rel_status,
            "discoveri-catalog-json-parity:local",
            "full",
            root / "packed" / DATES[1],
            relational=False,
        )
        assert active(rel) not in {first, second, full}
        assert fingerprint(rel) == fingerprint(legacy)
        if rel.execute(
            "SELECT to_regclass('catalog_relational_build.trials')"
        ).fetchone()[0]:
            assert (
                rel.execute(
                    "SELECT count(*) FROM catalog_relational_build.trials"
                ).fetchone()[0]
                == 4
            )
            rel.execute(
                "UPDATE catalog.generations SET displaced_at = now() - interval '49 hours' "
                "WHERE id = %s",
                (full,),
            )
            assert (full,) in rel.execute("SELECT ingestion.expire()").fetchall()
            assert (
                rel.execute(
                    "SELECT to_regclass(%s)",
                    (f"catalog_relational_build.search_documents_{full}",),
                ).fetchone()[0]
                is None
            )
            assert fingerprint(rel) == fingerprint(legacy)
            assert (
                rel.execute("""
                SELECT count(*) FROM pg_constraint
                WHERE conrelid IN (SELECT oid FROM pg_class
                    WHERE relnamespace = 'catalog_relational_build'::regnamespace)
                    AND NOT convalidated
                """).fetchone()[0]
                == 0
            )
            # Supabase's local postgres login cannot load auto_explain. Replay the
            # exact-key tier with the generation and query as its bound parameters.
            current = active(rel)
            plan = rel.execute(
                """
                EXPLAIN (ANALYZE, FORMAT JSON)
                SELECT k.group_name, k.mbid
                FROM catalog.search_keys AS k
                WHERE k.generation_id = %s AND k.search_key = %s AND k.entity_name
                ORDER BY k.mbid, k.group_name
                LIMIT 15
                """,
                (current, "lunar echo"),
            ).fetchone()[0]
            partition_names = set(re.findall(r"search_keys_[0-9]+", json.dumps(plan)))
            assert partition_names == {f"search_keys_{current}"}, plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", action="store_true")
    parser.add_argument("--partitioned", action="store_true")
    parser.add_argument("--port-base", type=int, default=57320)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        prefix="relational-test-", dir=ROOT / ".local"
    ) as temp:
        root = Path(temp)
        fixtures(root)
        name = root.name.replace("_", "-")
        relational = Local(root / "rel-db", root / "cache", name, args.port_base)
        legacy = Local(
            root / "json-db", root / "unused", name + "-json", args.port_base + 10
        )
        if args.partitioned:
            migrations(
                ROOT / "supabase/migrations", relational.state / "supabase/migrations"
            )
        try:
            rel_status = relational.database()
            json_status = legacy.database()
            assert rel_status["DB_URL"] != json_status["DB_URL"]
            compare(relational, legacy, rel_status, json_status, root, args.kind)
            if args.kind:
                before = hits(rel_status, "Tidal Pool")
                relational.shutdown()
                assert not relational.has_cluster()
                assert (
                    relational.cache / "fixtures" / DATES[0] / "SHA256SUMS"
                ).exists()
                assert hits(json_status, "Tidal Pool") == before
                assert hits(relational.database(), "Tidal Pool") == before
                relational.shutdown()
                relational.shutdown()
        finally:
            if relational.has_cluster():
                run("kind", "delete", "cluster", "--name", relational.name)
            for local in (legacy, relational):
                if (local.state / "supabase/config.toml").exists():
                    run(*local.supabase, "stop", "--no-backup")
    print("Paired relational and JSON import checks passed.")


if __name__ == "__main__":
    (ROOT / ".local").mkdir(exist_ok=True)
    main()
