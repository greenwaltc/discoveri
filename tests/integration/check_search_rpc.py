# /// script
# requires-python = ">=3.13"
# dependencies = ["psycopg[binary]==3.3.9", "PyYAML==6.0.4"]
# ///

"""Verify the restored search RPCs on fresh and previously populated databases."""

import json
import re
import shutil
import socket
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

import psycopg
import yaml
from check_ranked_cases import (
    FIXTURE,
    check_artist_title_rank,
    check_discovery_rank,
    check_filled_tier_skips_scoring,
    check_ranked_cases,
    check_release_rank,
    check_text_quality,
)
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
BASELINE = "20261201000000_initial_catalog.sql"
RESTORE = "20261204000100_restore_search_rpc.sql"
ROLES = ("anon", "authenticated")
CLIENT = build_opener(ProxyHandler({}))


@contextmanager
def disposable_stack(*, populated_upgrade, extra_migrations=()):
    with TemporaryDirectory(prefix="discoveri-search-rpc-") as directory:
        working = Path(directory)
        project = working / "supabase"
        migrations = project / "migrations"
        migrations.mkdir(parents=True)
        project_id = f"discoveri-search-{uuid4().hex[:10]}"
        config = (ROOT / "supabase/config.toml").read_text()
        config = config.replace('project_id = "discoveri"', f'project_id = "{project_id}"')
        config = re.sub(r"(?ms)^\[functions\.[^\]]+\].*?(?=^\[|\Z)", "", config)
        with ExitStack() as sockets:
            ports = {}
            for original in range(54320, 54330):
                reservation = sockets.enter_context(socket.socket())
                reservation.bind(("127.0.0.1", 0))
                ports[str(original)] = str(reservation.getsockname()[1])
        config = re.sub(r"\b5432[0-9]\b", lambda match: ports[match[0]], config)
        (project / "config.toml").write_text(config)
        for migration in (BASELINE,) if populated_upgrade else (BASELINE, RESTORE, *extra_migrations):
            shutil.copy(ROOT / "supabase/migrations" / migration, migrations)
        seed = (ROOT / "supabase/seed.sql").read_text()
        if populated_upgrade:
            seed = seed.replace("SELECT catalog.build_search_documents(1);\n", "")
        (project / "seed.sql").write_text(seed)

        command = ["supabase", "--workdir", str(working)]
        try:
            started = subprocess.run(
                command + ["start", "--exclude", "edge-runtime"],
                check=False, capture_output=True, text=True,
            )
            if started.returncode:
                raise RuntimeError(f"Disposable Supabase startup failed:\n{started.stdout}\n{started.stderr}")
            status = json.loads(subprocess.check_output(command + ["status", "-o", "json"]))
            yield status, command, migrations
        finally:
            subprocess.run(command + ["stop", "--no-backup"], check=True)


def send(status, path, body=None, token=None, schema=None):
    headers = {"apikey": status["PUBLISHABLE_KEY"], "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if schema:
        headers["Accept-Profile"] = schema
    request = Request(
        status["API_URL"] + path,
        data=None if body is None else json.dumps(body).encode(),
        headers=headers,
    )
    try:
        with CLIENT.open(request, timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


def assert_private_tables(db):
    for role in ROLES:
        assert db.execute("""
            SELECT count(*) FROM pg_tables
            WHERE schemaname IN ('catalog', 'ingestion')
              AND has_table_privilege(%s, format('%%I.%%I', schemaname, tablename),
                                      'SELECT,INSERT,UPDATE,DELETE,TRUNCATE')
        """, (role,)).fetchone() == (0,)
        assert db.execute("""
            SELECT has_function_privilege(%s, 'catalog.build_search_documents(bigint)', 'EXECUTE')
        """, (role,)).fetchone() == (False,)


def check_http(status, *, fresh):
    code, session = send(status, "/auth/v1/signup", {
        "email": "search-rpc-check@example.net", "password": "Disposable-Search-Test-42",
    })
    assert code == 200 and "access_token" in session, (code, "authentication failed")
    invalid = yaml.safe_load(FIXTURE.with_name("invalid-requests.yaml").read_text())
    for version in ("v1", "v2"):
        endpoint = f"/rest/v1/rpc/search_catalog_{version}"
        public = send(status, endpoint, {"query_text": "\u00a0Emancipator\u3000"})
        assert public[0] == 200 and public[1]["results"], public
        assert public[1]["results"][0]["mbid"] == "aa1d4315-5246-42b2-b62b-f997d046d8b2"
        for token in (None, session["access_token"]):
            assert send(status, endpoint, {"query_text": "Emancipator"}, token) == public
            assert send(status, endpoint, {"query_text": "a"}, token) == (200, {"results": []})
            assert send(status, endpoint, {"query_text": "zzxqpk"}, token) == (200, {"results": []})
            for case in invalid:
                code, _ = send(status, endpoint, case["request"], token)
                assert 400 <= code < 500, (version, case["name"], code)
            code, error = send(status, endpoint, {"query_text": "𠮷" * 129}, token)
            assert code == 400 and error["code"] == "22023", (version, code, error)
            assert send(status, "/rest/v1/entities?limit=1", token=token, schema="catalog")[0] >= 400
            assert send(status, "/rest/v1/runs?limit=1", token=token, schema="ingestion")[0] >= 400
        if fresh:
            code, ranked = send(status, endpoint, {"query_text": "Kid A", "result_limit": 0})
            assert code == 200 and len(ranked["results"]) == 1, (version, code, ranked)


def preserved_state(db):
    tables = db.execute("""
        SELECT schemaname, tablename FROM pg_tables
        WHERE schemaname IN ('catalog', 'ingestion') ORDER BY 1, 2
    """).fetchall()
    rows = {
        (schema, table): db.execute(sql.SQL("""
            SELECT count(*), md5(coalesce(string_agg(to_jsonb(r)::text, ',' ORDER BY to_jsonb(r)::text), ''))
            FROM {} AS r
        """).format(sql.Identifier(schema, table))).fetchone()
        for schema, table in tables
    }
    constraints = dict(db.execute("""
        SELECT c.conrelid::text || '.' || c.conname, pg_get_constraintdef(c.oid)
        FROM pg_constraint AS c JOIN pg_namespace AS n ON n.oid = c.connamespace
        WHERE n.nspname IN ('catalog', 'ingestion')
    """))
    indexes = dict(db.execute("""
        SELECT schemaname || '.' || indexname, indexdef FROM pg_indexes
        WHERE schemaname IN ('catalog', 'ingestion')
    """))
    grants = db.execute("""
        SELECT n.nspname, c.relname, c.relacl
        FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname IN ('catalog', 'ingestion') AND c.relkind IN ('r', 'p')
        ORDER BY 1, 2
    """).fetchall()
    return rows, constraints, indexes, grants


def check_upgrade(status, command, migrations):
    with psycopg.connect(status["DB_URL"], autocommit=True) as db:
        # Simulate a retained prepared hit without changing the pre-upgrade migration ledger.
        db.execute("""
            INSERT INTO catalog.search_documents
                (generation_id, group_name, mbid, search_text, search_vector)
            SELECT generation_id, group_name, mbid, 'emancipator',
                   to_tsvector('pg_catalog.simple', 'emancipator')
            FROM catalog.entities WHERE display_name = 'Emancipator' AND group_name = 'artists'
        """)
        db.execute("""
            INSERT INTO catalog.search_keys (generation_id, group_name, mbid, search_key, entity_name)
            SELECT generation_id, group_name, mbid, search_text, true FROM catalog.search_documents
        """)
        before = preserved_state(db)
        shutil.copy(ROOT / "supabase/migrations" / RESTORE, migrations)
        subprocess.run(command + ["migration", "up"], check=True)
        after = preserved_state(db)
        assert before[0] == after[0] and before[1] == after[1] and before[3] == after[3]
        assert before[2].items() <= after[2].items()
        assert db.execute("SELECT version FROM supabase_migrations.schema_migrations ORDER BY version").fetchall() == [
            (BASELINE.split("_")[0],), (RESTORE.split("_")[0],),
        ]
        assert_private_tables(db)
        check_http(status, fresh=False)


def main():
    with disposable_stack(populated_upgrade=False) as (status, _, _):
        with psycopg.connect(status["DB_URL"], autocommit=True) as db:
            assert_private_tables(db)
            check_ranked_cases(db)
            check_artist_title_rank(db)
            check_text_quality(db)
            check_filled_tier_skips_scoring(db)
            check_release_rank(db)
            check_discovery_rank(db)
        check_http(status, fresh=True)
        print("Fresh database SQL and HTTP search cases passed", flush=True)
    with disposable_stack(populated_upgrade=True) as (status, command, migrations):
        check_upgrade(status, command, migrations)
        print("Populated database upgrade and HTTP search cases passed", flush=True)


if __name__ == "__main__":
    main()
