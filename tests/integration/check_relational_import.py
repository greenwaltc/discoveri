"""Verify relational catalog imports on disposable Supabase projects."""

import argparse
import bz2
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import run as process
from unittest.mock import patch
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from catalog_relational_worker import publication, release_context
from catalog_relational_worker.publication import relay_batch
from catalog_relational_worker.source import Snapshot, resolve

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/dev"))
sys.path.insert(0, str(ROOT / "tests/performance"))
from check_ranked_cases import (
    check_artist_title_rank,
    check_discovery_rank,
    check_filled_tier_skips_scoring,
    check_ranked_cases,
    check_release_rank,
    check_text_quality,
)
from relational_cluster import EXPIRY, IMAGE, Local, output, run
from relational_index_experiment import migrations

DATES = ("20260101-000000", "20260108-000000")
FIXTURES = ROOT / "tests/fixtures/musicbrainz-relational"
ALLOWLIST = FIXTURES / "artists.yaml"


def hits(stack, query, version="v1", token=None):
    headers = {
        "apikey": stack.get("PUBLISHABLE_KEY") or stack["ANON_KEY"],
        "Content-Type": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        stack["API_URL"] + f"/rest/v1/rpc/search_catalog_{version}",
        data=json.dumps({"query_text": query}).encode(),
        headers=headers,
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def check_http_roles(stack, query="Copper Bell"):
    request = Request(
        stack["API_URL"] + "/auth/v1/signup",
        data=json.dumps({
            "email": "ranking-check@example.net", "password": "Disposable-Test-Password-42",
        }).encode(),
        headers={
            "apikey": stack["PUBLISHABLE_KEY"],
            "Content-Type": "application/json",
        },
    )
    with urlopen(request, timeout=10) as response:
        token = json.load(response)["access_token"]
    for version in ("v1", "v2"):
        public = hits(stack, query, version)
        assert public["results"] and hits(stack, query, version, token) == public


def fixtures(work):
    run(
        sys.executable,
        str(ROOT / "tests/fixtures/musicbrainz-relational/pack.py"),
        str(work),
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


def check_capacity_guard():
    filesystem = "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/root 90000000 9900000 80100000 11% /"
    with patch(
        "relational_cluster.output", side_effect=["MemAvailable: 1024 kB", filesystem]
    ) as command:
        try:
            Local().capacity(recovery=True)
        except ValueError as error:
            assert "Insufficient Docker host headroom" in str(error)
        else:
            raise AssertionError("Capacity check accepted an undersized host")
        assert command.call_args_list[0].args == (
            "docker", "exec", "supabase_db_discoveri", "cat", "/proc/meminfo"
        )


def check_development_destination():
    local = Local()
    settings = {"API_URL": "http://127.0.0.1:54321"}
    with patch("relational_cluster.output", return_value=json.dumps(settings)) as command:
        assert local.database() == settings
        command.assert_called_once_with("supabase", "--workdir", str(ROOT), "status", "-o", "json")
    with (
        patch.object(local, "has_cluster", return_value=True),
        patch("relational_cluster.run") as command,
    ):
        local.shutdown()
        command.assert_called_once_with(
            "kind", "delete", "cluster", "--name", local.name, "--kubeconfig", local.kube[2]
        )


def check_preparation_resume(settings, db):
    before = active(db)
    expected = fingerprint(db)
    manifest = '{"archive":{"sha256":"resume-test"}}'
    with psycopg.connect(settings["DB_URL"], autocommit=True) as first:
        candidate, outcome = first.execute(
            "SELECT * FROM ingestion.relational_entry('20260109-000000','full','',%s::jsonb)",
            (manifest,),
        ).fetchone()
        assert outcome == "load"
        first.execute("""
            INSERT INTO catalog.entities
            SELECT %s, group_name, mbid, display_name, subtype, artist_credit, aliases, artwork_release_mbid
            FROM catalog.entities WHERE generation_id = %s
            """, (candidate, before))
        first.execute("""
            INSERT INTO catalog.artist_credits
                (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
            SELECT %s, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase
            FROM catalog.artist_credits WHERE generation_id = %s
            """, (candidate, before))
        first.execute("SELECT ingestion.open_copy_stage()")
        with first.transaction():
            first.execute("""
                INSERT INTO pg_temp.discoveri_catalog_input
                SELECT group_name, mbid, display_name, subtype, aliases, artwork_release_mbid,
                    '{}'::uuid[], '{}'::text[], '{}'::text[]
                FROM catalog.entities WHERE generation_id = %s AND group_name = 'artists'
                ORDER BY mbid LIMIT 1
                """, (candidate,))
            first.execute("SELECT ingestion.compare_relational_batch(%s)", (candidate,))
            try:
                with first.transaction():
                    first.execute("UPDATE pg_temp.discoveri_catalog_input SET display_name = 'Changed'")
                    first.execute("SELECT ingestion.compare_relational_batch(%s)", (candidate,))
            except psycopg.DataError:
                pass
            else:
                raise AssertionError("Reconciliation accepted changed data with equal counts")
        counts = first.execute("""
            SELECT jsonb_object_agg(group_name, jsonb_build_object('emitted', count))
            FROM (SELECT group_name, count(*) FROM catalog.entities WHERE generation_id = %s
                  GROUP BY group_name) AS groups
            """, (candidate,)).fetchone()[0]
        adoption = "SELECT ingestion.adopt_relational_load(%s, %s::jsonb, %s)"
        for totals, digest, message in (
            (counts, "wrong", "archive digest"),
            ({**counts, "songs": {"emitted": 999}}, "resume-test", "unexpected document count"),
        ):
            try:
                first.execute(adoption, (candidate, json.dumps(totals), digest))
            except psycopg.Error as error:
                assert message in str(error)
            else:
                raise AssertionError("Adoption accepted an incorrect digest or count")
        try:
            with first.transaction():
                first.execute(
                    "DELETE FROM catalog.artist_credits WHERE generation_id = %s AND group_name = 'songs'",
                    (candidate,),
                )
                first.execute(adoption, (candidate, json.dumps(counts), "resume-test"))
        except psycopg.errors.RaiseException as error:
            assert "missing or inconsistent songs credits" in str(error)
        else:
            raise AssertionError("Adoption accepted missing credits")
        log = io.StringIO()
        with redirect_stdout(log):
            publication.adopt_legacy_load(
                first, candidate, counts, "resume-test", {"generation": candidate}
            )
        progress = [json.loads(line) for line in log.getvalue().splitlines()]
        assert all(event["status"] == "adoption_progress" for event in progress)
        assert [(event.get("group"), event.get("checked")) for event in progress] == [
            ("albums", 0), ("albums", counts["albums"]["emitted"]),
            ("songs", 0), ("songs", counts["songs"]["emitted"]),
            (None, None),
        ]
        assert progress[-1]["phase"] == "entity_counts"
        assert first.execute(
            "SELECT adoption->>'verification' FROM ingestion.relational_preparation WHERE generation_id = %s",
            (candidate,),
        ).fetchone() == ("operator_counts_and_database_credit_integrity",)
        mark = first.execute("SELECT ingestion.step_relational(%s,1)", (candidate,)).fetchone()[0]
        assert mark["phase"] == "ranking_fields" and mark["last_mbid"] and not mark["selected"]
        class PausePreparation(Exception):
            pass

        try:
            with first.transaction():
                first.execute("SELECT ingestion.step_relational(%s,1)", (candidate,))
                raise PausePreparation
        except PausePreparation:
            pass
        assert db.execute(
            "SELECT last_mbid::text, document_counts, selected FROM catalog.ranking_revisions "
            "WHERE generation_id = %s", (candidate,)
        ).fetchone() == (mark["last_mbid"], [1, 0, 0], False)
        try:
            db.execute("SELECT ingestion.step_relational(%s,1)", (candidate,))
        except psycopg.errors.RaiseException as error:
            assert "import session lock" in str(error)
        else:
            raise AssertionError("Preparation accepted a session without the lock")
        try:
            first.execute("SELECT ingestion.merge_copy_batch(%s)", (candidate,))
        except psycopg.errors.RaiseException as error:
            assert "sealed" in str(error)
        else:
            raise AssertionError("Sealed candidate accepted another COPY batch")
    assert active(db) == before
    with psycopg.connect(settings["DB_URL"], autocommit=True) as resumed:
        assert resumed.execute(
            "SELECT * FROM ingestion.relational_entry('20260109-000000','full','',%s::jsonb)",
            (manifest,),
        ).fetchone() == (candidate, "resume")
        for _ in range(100):
            progress = resumed.execute("SELECT ingestion.step_relational(%s,1)", (candidate,)).fetchone()[0]
            if progress["phase"] == "ready":
                break
        else:
            raise AssertionError("Fixture never reached readiness")
        resumed.execute("SELECT ingestion.publish(%s)", (candidate,))
    assert active(db) == candidate
    assert fingerprint(db) == expected


def container(
    local,
    status,
    image,
    mode,
    directory,
    expected_error=None,
    *,
    capture=False,
    memory=None,
    backfill_release_context=None,
):
    dsn = make_conninfo(status["DB_URL"], host=f"supabase_db_{local.name}", port=5432)
    variable = "RELATIONAL_DATABASE_URL"
    flags = [
        "--mode",
        mode,
        "--fixture-dir",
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
    if backfill_release_context is not None:
        flags += ["--backfill-release-context", str(backfill_release_context)]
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
            if member.name == "mbdump/track" and case in {"track_width", "track_integer"}:
                first, _, rest = contents.partition(b"\n")
                fields = first.split(b"\t")
                if case == "track_width":
                    fields.pop()
                else:
                    fields[2] = b"not-an-integer"
                contents = b"\t".join(fields) + b"\n" + rest
            member.size = len(contents)
            modified.addfile(member, io.BytesIO(contents))
    if case == "truncated":
        # A complete tar can reach PostgreSQL before the decoder checks a later stream.
        with archive.open("ab") as output:
            output.write(bz2.compress(b"trailer" * 4096)[:-10])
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
        ("truncated", "bzip2 decompression failed"),
        ("empty", "Empty or unexpected document count"),
        ("track_width", "track:1: expected 12 COPY fields"),
        ("track_integer", "invalid input syntax for type integer"),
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


def check_copy_recovery(status, observer):
    with (
        psycopg.connect(status["DB_URL"], autocommit=True) as source,
        psycopg.connect(status["DB_URL"], autocommit=True) as destination,
    ):
        destination.execute("SET ROLE catalog_worker")
        candidate = destination.execute(
            "SELECT run_id FROM ingestion.begin_run('20260110-000000','full','','relational-core/1','{}')"
        ).fetchone()[0]
        previous = active(observer)
        destination.execute("SELECT ingestion.open_copy_stage()")
        source.execute("""
            CREATE TEMP TABLE relay_rows (source_id integer, mbid uuid, fail boolean);
            INSERT INTO relay_rows VALUES
                (1, '10000000-0000-4000-8000-000000000001', false),
                (2, '10000000-0000-4000-8000-000000000002', true),
                (3, '10000000-0000-4000-8000-000000000001', false);
            CREATE TEMP VIEW artists AS
            SELECT source_id, mbid, 'artists'::text AS group_name,
                   CASE WHEN fail THEN (1 / (source_id - source_id))::text
                        ELSE repeat('å', 70000) END AS name,
                   'Person'::text AS subtype, ARRAY['Alias']::text[] AS aliases,
                   NULL::uuid AS artwork_release_mbid, ARRAY[]::uuid[] AS mbids,
                   ARRAY[]::text[] AS names, ARRAY[]::text[] AS join_phrases
            FROM relay_rows ORDER BY source_id
        """)
        try:
            relay_batch(source, destination, candidate, "artists", (1, 2))
        except psycopg.errors.DivisionByZero:
            pass
        else:
            raise AssertionError("Relay accepted a failing source COPY")
        assert observer.execute(
            "SELECT count(*) FROM catalog.entities WHERE generation_id = %s", (candidate,)
        ).fetchone() == (0,)
        assert relay_batch(source, destination, candidate, "artists", (0, 0)) == (0, 0)
        assert relay_batch(source, destination, candidate, "artists", (1, 1))[0] == 1
        assert relay_batch(source, destination, candidate, "artists", (1, 1), compare=True)[0] == 1
        try:
            relay_batch(source, destination, candidate, "artists", (3, 3))
        except psycopg.errors.UniqueViolation:
            pass
        else:
            raise AssertionError("Relay accepted a duplicate after staging")
        assert observer.execute(
            "SELECT count(*) FROM catalog.entities WHERE generation_id = %s", (candidate,)
        ).fetchone() == (1,)
        assert active(observer) == previous
        destination.execute("SELECT ingestion.fail_run(%s, '{}')", (candidate,))
    assert (candidate,) in observer.execute("SELECT ingestion.expire()").fetchall()
    assert active(observer) == previous


def check_load_receipts(settings, observer):
    previous = active(observer)
    fingerprints = fingerprint(observer)
    snapshot = Snapshot("20260111-000000", "unused", "receipt-test", b"", None, None)
    manifest = Jsonb(snapshot.provenance())
    entry = "SELECT * FROM ingestion.relational_entry(%s, 'full', '', %s)"
    with psycopg.connect(settings["DB_URL"], autocommit=True) as source:
        groups = []
        for group in ("artists", "albums", "songs"):
            source.execute(
                sql.SQL("""
                    CREATE TEMP VIEW {} AS
                    SELECT row_number() OVER (ORDER BY e.mbid) + 1 AS source_id,
                        e.group_name, e.mbid, e.display_name AS name, e.subtype, e.aliases,
                        e.artwork_release_mbid, coalesce(c.mbids, '{{}}') AS mbids,
                        coalesce(c.names, '{{}}') AS names,
                        coalesce(c.join_phrases, '{{}}') AS join_phrases
                    FROM catalog.entities AS e
                    LEFT JOIN LATERAL (
                        SELECT array_agg(artist_mbid ORDER BY position) AS mbids,
                            array_agg(credited_name ORDER BY position) AS names,
                            array_agg(join_phrase ORDER BY position) AS join_phrases
                        FROM catalog.artist_credits AS c
                        WHERE (c.generation_id, c.group_name, c.entity_mbid) =
                            (e.generation_id, e.group_name, e.mbid)
                    ) AS c ON true
                    WHERE e.generation_id = {} AND e.group_name = {}
                    """).format(sql.Identifier(group), sql.Literal(previous), sql.Literal(group))
            )
            (total,) = source.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(group))
            ).fetchone()
            groups.append({"group_name": group, "first_id": 1, "last_id": total + 1, "input_count": total})

        with psycopg.connect(settings["DB_URL"], autocommit=True) as writer:
            writer.execute("SET ROLE catalog_worker")
            candidate, disposition = writer.execute(entry, (snapshot.date, manifest)).fetchone()
            assert disposition == "load"
            writer.execute(
                "SELECT ingestion.plan_relational_load(%s, 1, 1, %s)", (candidate, Jsonb(groups))
            )
            writer.execute("SELECT ingestion.open_copy_stage()")
            assert writer.execute("SELECT ingestion.finish_relational_load(%s)", (candidate,)).fetchone() == (False,)
            assert relay_batch(source, writer, candidate, "artists", (1, 1), receipt=True) == (0, 0)
            with writer.transaction(force_rollback=True):
                assert relay_batch(source, writer, candidate, "artists", (2, 2), receipt=True)[0] == 1
        assert observer.execute(
            "SELECT first_id, emitted FROM ingestion.relational_load_receipts WHERE generation_id=%s",
            (candidate,),
        ).fetchall() == [(1, 0)]
        assert observer.execute(
            "SELECT count(*) FROM catalog.entities WHERE generation_id=%s", (candidate,)
        ).fetchone() == (0,)

        with psycopg.connect(settings["DB_URL"], autocommit=True) as writer:
            writer.execute("SET ROLE catalog_worker")
            assert writer.execute(entry, (snapshot.date, manifest)).fetchone() == (candidate, "resume_load")
            saved = writer.execute(
                "SELECT ingestion.plan_relational_load(%s, 1, 1, %s)", (candidate, Jsonb(groups))
            ).fetchone()[0]
            assert saved["artists"]["next_id"] == 2
            for statement, fragment in (
                ("SELECT ingestion.plan_relational_load(%s, 2, 1)", "original projection version"),
                ("SELECT ingestion.merge_copy_batch(%s)", "requires its relational load receipts"),
                ("SELECT ingestion.seal_relational(%s, '{}')", "requires its relational load receipts"),
            ):
                try:
                    writer.execute(statement, (candidate,))
                except psycopg.errors.RaiseException as error:
                    assert fragment in str(error)
                else:
                    raise AssertionError(f"Tracked candidate accepted {statement}")
            writer.execute("SELECT ingestion.open_copy_stage()")
            for group_plan in groups:
                group = group_plan["group_name"]
                for source_id in range(saved[group]["next_id"], group_plan["last_id"] + 1):
                    relay_batch(source, writer, candidate, group, (source_id, source_id), receipt=True)
            # This synthetic receipt recovery source has no official editions.
            release_context.open_build(writer, candidate, snapshot, "full", "", backfill=False)
            writer.execute(
                "SELECT ingestion.plan_release_context(%s, %s)",
                (candidate, Jsonb([
                    {"group_name": group, "first_id": None, "last_id": None, "expected": 0}
                    for group in ("albums", "songs")
                ])),
            )
            release_context.step(writer, candidate, 1)
            # Disconnect after the official input and entity COPY have committed.

    assert active(observer) == previous
    with (
        psycopg.connect(settings["DB_URL"], autocommit=True) as writer,
        patch.object(publication, "SOURCE_ID_RANGE_WIDTH", 1),
        patch.object(publication, "acquire", side_effect=AssertionError("Archive opened during sealing")),
    ):
        publication.publish(writer, snapshot, "full", [], "", Path("/unused"), None)
    assert active(observer) == candidate
    assert fingerprint(observer) == fingerprints


def check_build_failures(db):
    definition = db.execute(
        "SELECT pg_get_functiondef('catalog.build_search_documents_v1(bigint)'::regprocedure)"
    ).fetchone()[0]
    marker = "    -- Recreate constraints with their supporting indexes"
    if marker not in definition:
        return
    active_before = active(db)
    for statement, error in (
        (
            (
                "INSERT INTO catalog_relational_build.search_documents "
                "TABLE catalog_relational_build.search_documents;"
            ),
            psycopg.errors.UniqueViolation,
        ),
        (
            "UPDATE catalog_relational_build.search_documents SET generation_id = candidate_id + 1;",
            psycopg.errors.CheckViolation,
        ),
        (
            (
                "UPDATE catalog_relational_build.search_documents "
                "SET mbid = 'ff000000-0000-4000-8000-000000000000';"
            ),
            psycopg.errors.ForeignKeyViolation,
        ),
        ("RAISE EXCEPTION 'test interruption' USING ERRCODE = '57014';", psycopg.errors.QueryCanceled),
    ):
        try:
            with db.transaction(force_rollback=True):
                db.execute("""
                    INSERT INTO catalog.generations (id, source) VALUES (999, 'test');
                    INSERT INTO catalog.entities
                        (generation_id, group_name, mbid, display_name, subtype)
                    VALUES (999, 'artists', '10000000-0000-4000-8000-000000000001', 'Test', 'Person')
                """)
                db.execute(definition.replace(marker, f"    {statement}\n{marker}", 1))
                db.execute("SELECT catalog.build_search_documents(999)")
        except error:
            pass
        else:
            raise AssertionError(f"Unexpected success for injected {error.__name__}")
        assert active(db) == active_before
        assert db.execute(
            "SELECT to_regclass('catalog_relational_build.search_documents')"
        ).fetchone() == (None,)


def check_release_backfill(local, settings, db, source, kind):
    target = active(db)
    expected = db.execute(
        """SELECT group_name, mbid FROM catalog.official_release_entities
           WHERE generation_id = %s ORDER BY group_name, mbid""", (target,),
    ).fetchall()
    versions = db.execute(
        "SELECT mbid, flags FROM catalog.recording_versions WHERE generation_id = %s ORDER BY mbid",
        (target,),
    ).fetchall()
    assert expected and versions
    db.execute("DELETE FROM catalog.release_contexts WHERE generation_id = %s", (target,))
    db.execute("UPDATE catalog.ranking_revisions SET selected = false WHERE generation_id = %s", (target,))
    snapshot = resolve(None, source, fixture=True)
    (scope,) = db.execute("SELECT scope FROM ingestion.runs WHERE id = %s", (target,)).fetchone()
    groups = Jsonb([
        {"group_name": "albums", "first_id": 1, "last_id": 20001, "expected": 0},
        {"group_name": "songs", "first_id": None, "last_id": None, "expected": 0},
    ])
    merge = "SELECT ingestion.merge_release_context(%s, 'albums', 1, 20000, %s)"
    empty_digest = "d41d8cd98f00b204e9800998ecf8427e"
    plan = "SELECT ingestion.plan_release_context(%s, %s)"
    with psycopg.connect(settings["DB_URL"], autocommit=True) as worker:
        worker.execute("SET ROLE catalog_worker")
        assert release_context.open_build(worker, target, snapshot, "subset", scope, backfill=True) == "official"
        try:
            worker.execute("SELECT ingestion.activate_release_context_backfill(%s)", (target,))
        except psycopg.errors.RaiseException as error:
            assert "completed release-context backfill" in str(error)
        else:
            raise AssertionError("Release-context activation accepted an incomplete build")
        worker.execute(plan, (target, groups))
        try:
            with worker.transaction():
                worker.execute("SELECT ingestion.open_release_context_stage()")
                worker.execute(merge, (target, "wrong"))
        except psycopg.errors.RaiseException as error:
            assert "destination identities differ" in str(error)
        else:
            raise AssertionError("Release context accepted a mismatched range digest")
        assert worker.execute(plan, (target, groups)).fetchone()[0]["albums"]["next_id"] == 1
        assert hits(settings, "Night Signals", "v1")["results"]
        with worker.transaction():
            worker.execute("SELECT ingestion.open_release_context_stage()")
            assert worker.execute(merge, (target, empty_digest)).fetchone() == (0,)
    with psycopg.connect(settings["DB_URL"], autocommit=True) as restarted:
        restarted.execute("SET ROLE catalog_worker")
        release_context.open_build(restarted, target, snapshot, "subset", scope, backfill=True)
        assert restarted.execute(plan, (target, groups)).fetchone()[0]["albums"]["next_id"] == 20001
    db.execute("DELETE FROM catalog.release_contexts WHERE generation_id = %s", (target,))
    for _ in range(2):
        if kind:
            ref = local.create_job([
                "--mode", "subset", "--allowlist", "/cache/artists.yaml",
                "--fixture-dir", f"/cache/fixtures/{snapshot.date}",
                "--backfill-release-context", str(target),
            ])
            local.wait(ref)
            logs = output(*local.kube, "logs", ref)
        else:
            logs = container(
                local, settings, IMAGE, "subset", source, capture=True, backfill_release_context=target,
            ).stdout
        terminal = json.loads(logs.splitlines()[-1])
        assert terminal["status"] == "release_context_activated" and terminal["ranking_revision"] == 1
        local.verify_release_context(settings, target, snapshot.date)
        assert hits(settings, "Ni", "v1") == hits(settings, "Ni", "v2")
    assert db.execute(
        """SELECT group_name, mbid FROM catalog.official_release_entities
           WHERE generation_id = %s ORDER BY group_name, mbid""", (target,),
    ).fetchall() == expected
    assert db.execute(
        "SELECT mbid, flags FROM catalog.recording_versions WHERE generation_id = %s ORDER BY mbid",
        (target,),
    ).fetchall() == versions
    (revision,) = db.execute("SELECT max(revision) FROM ingestion.switches").fetchone()
    selection = "SELECT ingestion.select_active_release_context(%s, %s, %s)"
    try:
        db.execute(selection, (target, revision + 1, True))
    except psycopg.errors.RaiseException as error:
        assert "publication revision" in str(error)
    else:
        raise AssertionError("Release-context activation accepted a stale revision")
    for selected in (True, False):
        db.execute(selection, (target, revision, selected))
        assert db.execute(
            "SELECT selected FROM catalog.release_contexts WHERE generation_id = %s", (target,)
        ).fetchone() == (selected,)
        assert db.execute(
            "SELECT selected FROM catalog.ranking_revisions WHERE generation_id = %s AND revision = 1",
            (target,),
        ).fetchone() == (selected,)
        assert hits(settings, "Night Signals", "v2")["results"]

def check_scratch(work):
    archive = work / "core" / DATES[0] / "mbdump.tar.bz2"
    decoder_tests = ROOT / "services/catalog-relational-worker/tests"
    run(
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "-v",
        f"{decoder_tests}:/decoder-tests:ro",
        "--entrypoint",
        "/worker/.venv/bin/python",
        IMAGE,
        "-B",
        "-m",
        "unittest",
        "discover",
        "-s",
        "/decoder-tests",
        "-p",
        "test_decoder.py",
    )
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


def exercise(relational, rel_status, root, kind):
    # Freeze the already verified catalog and ordered responses for these exact fixtures.
    expected = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
    official = json.loads((FIXTURES / "official.json").read_text(encoding="utf-8"))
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
    with psycopg.connect(rel_status["DB_URL"], autocommit=True) as rel:
        partitioned = rel.execute(
            "SELECT to_regclass('catalog_relational_build.trials') IS NOT NULL"
        ).fetchone()[0]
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
                relational.verify_publication(ref, rel_status)
            else:
                source = root / "core" / date
                if mode == "subset" and date == DATES[1]:
                    reordered = root / "reordered" / date
                    changed_archive(source, reordered, "reordered")
                    source = reordered
                container(relational, rel_status, IMAGE, mode, source)
            case = expected[f"{mode}/{date}"]
            assert fingerprint(rel) == case["fingerprint"], (date, mode)
            assert dict(rel.execute(
                """SELECT f.group_name, array_agg(f.mbid::text ORDER BY f.mbid)
                   FROM catalog.official_release_entities AS f
                   JOIN catalog.active_generation AS a USING (generation_id)
                   JOIN catalog.release_contexts AS c USING (generation_id)
                   WHERE c.selected GROUP BY f.group_name"""
            )) == official, (date, mode)
            assert dict(rel.execute(
                """SELECT mbid::text, flags FROM catalog.recording_versions
                   JOIN catalog.active_generation USING (generation_id)"""
            )) == {
                "10000000-0000-4000-8000-000000000075": 1,
                "10000000-0000-4000-8000-000000000077": 2,
            }, (date, mode)
            assert rel.execute(
                """SELECT document_counts = ARRAY(
                     SELECT count(*) FROM catalog.ranking_documents
                     WHERE generation_id = g.generation_id GROUP BY group_name
                     ORDER BY array_position(ARRAY['artists', 'albums', 'songs'], group_name))
                   FROM catalog.ranking_revisions AS g
                   JOIN catalog.active_generation USING (generation_id) WHERE g.selected"""
            ).fetchone() == (True,)
            for query, response in case["queries"].items():
                assert hits(rel_status, query) == response, (date, mode, query)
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
        assert rel.execute(
            "SELECT revision FROM catalog.ranking_revisions WHERE generation_id = %s AND selected",
            (first,),
        ).fetchone() == (1,)
        assert hits(rel_status, "Copper Bell")["results"]
        check_http_roles(rel_status)
        assert not hits(rel_status, "Tidal Pool")["results"]
        (root / "core" / DATES[1] / "mbdump.tar.bz2").unlink()
        # A replay after rollback uses only metadata even when the source archive is gone.
        container(relational, rel_status, IMAGE, "full", root / "core" / DATES[1])
        assert active(rel) == first
        assert fingerprint(rel) == expected[f"subset/{DATES[0]}"]["fingerprint"]
        if not partitioned:
            check_ranked_cases(rel)
            check_artist_title_rank(rel)
            check_text_quality(rel)
            check_filled_tier_skips_scoring(rel)
            check_release_rank(rel)
            check_discovery_rank(rel)
        if not partitioned:
            check_release_backfill(relational, rel_status, rel, root / "core" / DATES[0], kind)
            if not kind:
                check_preparation_resume(rel_status, rel)
        if partitioned:
            assert (
                rel.execute(
                    "SELECT count(*) FROM catalog_relational_build.trials"
                ).fetchone()[0]
                == 3
            )
            rel.execute(
                "UPDATE catalog.generations SET displaced_at = now() - interval '49 hours' "
                "WHERE id = %s",
                (full,),
            )
            assert (full,) in rel.execute("SELECT ingestion.expire()").fetchall()
            assert rel.execute(
                "SELECT id FROM catalog.generations WHERE id = %s", (second,)
            ).fetchone() == (second,)
            assert (
                rel.execute(
                    "SELECT to_regclass(%s)",
                    (f"catalog_relational_build.search_documents_{full}",),
                ).fetchone()[0]
                is None
            )
            assert fingerprint(rel) == expected[f"subset/{DATES[0]}"]["fingerprint"]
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
            with (
                rel.transaction(),
                psycopg.connect(rel_status["DB_URL"], autocommit=True) as rollback,
            ):
                assert rel.execute("SELECT * FROM ingestion.expire()").fetchall() == []
                rollback.execute("SET lock_timeout = '100ms'")
                try:
                    rollback.execute("SELECT ingestion.rollback(%s, %s)", (current, second))
                except psycopg.errors.LockNotAvailable:
                    pass
                else:
                    raise AssertionError("Rollback crossed the expiry transaction lock")
            assert active(rel) == current
            check_build_failures(rel)
        check_copy_recovery(rel_status, rel)
        if not kind and not partitioned:
            check_load_receipts(rel_status, rel)


def check_seeded_upgrade(root, port):
    local = Local(root / "seed-db", root / "unused", root.name + "-seed", port)
    source = ROOT / "supabase/migrations"
    retirement = source / "20261129000600_retire_snapshot_json_loader.sql"
    target = local.state / "supabase/migrations"
    target.mkdir(parents=True)
    migrations_before = sorted(path for path in source.glob("*.sql") if path < retirement)
    migrations_after = sorted(path for path in source.glob("*.sql") if path >= retirement)
    for migration in migrations_before:
        shutil.copyfile(migration, target / migration.name)
    shutil.copytree(ROOT / "supabase/tests", target.parent / "tests")
    try:
        status = local.database()
        with psycopg.connect(status["DB_URL"], autocommit=True) as db:
            seed = (ROOT / "supabase/seed.sql").read_text(encoding="utf-8")
            legacy_seed, group_artwork = seed.split("-- Release-group artwork for the chosen edition.\n", 1)
            db.execute(legacy_seed)
            before = fingerprint(db)
            response = hits(status, "Kid A")
            assert response["results"]
            for migration in migrations_after:
                shutil.copyfile(migration, target / migration.name)
            run(*local.supabase, "migration", "up")
            assert active(db) == 1 and fingerprint(db) == before
            assert hits(status, "Kid A") == response
            assert hits(status, "Kid A", "v2") == response
            db.execute(group_artwork)
        run(*local.supabase, "test", "db", "supabase/tests")
        process(
            [sys.executable, ROOT / "tests/integration/check_local_search.py"],
            cwd=local.state,
            check=True,
        )
    finally:
        run(*local.supabase, "stop", "--no-backup")


def main():
    check_capacity_guard()
    check_development_destination()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", action="store_true")
    parser.add_argument("--partitioned", action="store_true")
    parser.add_argument("--heap-first", action="store_true", help="defer all candidate indexes")
    parser.add_argument("--port-base", type=int, default=57320)
    args = parser.parse_args()
    if not 1 <= args.port_base <= 65533:
        parser.error("--port-base must allow three consecutive ports")
    with tempfile.TemporaryDirectory(
        prefix="relational-test-", dir=ROOT / ".local"
    ) as temp:
        root = Path(temp)
        fixtures(root)
        name = root.name.replace("_", "-").rstrip("-")
        relational = Local(root / "rel-db", root / "cache", name, args.port_base)
        if args.partitioned or args.heap_first:
            migrations(
                ROOT / "supabase/migrations", relational.state / "supabase/migrations",
                heap_first=args.heap_first,
            )
        try:
            rel_status = relational.database()
            exercise(relational, rel_status, root, args.kind)
            if args.kind:
                before = hits(rel_status, "Tidal Pool")
                relational.shutdown()
                assert not relational.has_cluster()
                assert (
                    relational.cache / "fixtures" / DATES[0] / "SHA256SUMS"
                ).exists()
                assert hits(relational.database(), "Tidal Pool") == before
                relational.shutdown()
                relational.shutdown()
        finally:
            if relational.has_cluster():
                run("kind", "delete", "cluster", "--name", relational.name)
            if (relational.state / "supabase/config.toml").exists():
                run(*relational.supabase, "stop", "--no-backup")
        if not (args.kind or args.partitioned or args.heap_first):
            check_seeded_upgrade(root, args.port_base)
    print("Relational catalog import checks passed.")


if __name__ == "__main__":
    (ROOT / ".local").mkdir(exist_ok=True)
    main()
