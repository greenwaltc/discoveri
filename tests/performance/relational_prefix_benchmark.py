"""Compare the canonical and sharded prefix builders on isolated PostgreSQL candidates."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/integration"))
from check_relational_import import IMAGE, Local, active, container, run

BASELINE = ROOT / "supabase/migrations/20261127000400_initial_catalog.sql"
SHARDED = Path(__file__).with_name("relational_sharded_prefix.sql")
EXPLAIN = "EXPLAIN (ANALYZE, BUFFERS, WAL, TIMING OFF, FORMAT JSON) "


def oracle(candidate):
    text = BASELINE.read_text()
    prefix = text[text.index("    INSERT INTO catalog.short_prefix_winners"):]
    return (
        prefix.split("\nEND;", 1)[0]
        .replace("catalog.short_prefix_winners", "pg_temp.prefix_trial")
        .replace("catalog.search_keys", "pg_temp.prefix_keys")
        .replace("candidate_id", str(candidate))
    )


def difference(db):
    return db.execute("""
        SELECT (SELECT count(*) FROM (
                    TABLE pg_temp.prefix_expected EXCEPT ALL TABLE pg_temp.prefix_trial
                ) AS missing)
             + (SELECT count(*) FROM (
                    TABLE pg_temp.prefix_trial EXCEPT ALL TABLE pg_temp.prefix_expected
                ) AS added)
    """).fetchone()[0]


def build(db, candidate, variant, key_query, parameters):
    db.execute("TRUNCATE pg_temp.prefix_trial")
    db.execute("CREATE TEMP TABLE prefix_keys (LIKE catalog.search_keys INCLUDING ALL)")
    db.execute(key_query, parameters)
    started = monotonic()
    if variant != "control":
        db.execute("ANALYZE pg_temp.prefix_keys")
    analyze_seconds = monotonic() - started
    started = monotonic()
    if variant == "sharded":
        plan = db.execute(
            EXPLAIN + "SELECT pg_temp.sharded_prefixes(%s, 'pg_temp.prefix_keys', 'pg_temp.prefix_trial')",
            (candidate,),
        ).fetchone()[0][0]
    else:
        plan = db.execute(EXPLAIN + oracle(candidate)).fetchone()[0][0]
    build_seconds = monotonic() - started
    (rows,) = db.execute("SELECT count(*) FROM pg_temp.prefix_trial").fetchone()
    db.execute("DROP TABLE pg_temp.prefix_keys")
    return {
        "variant": variant, "analyze_seconds": analyze_seconds, "build_seconds": build_seconds,
        "rows": rows, "plan": plan,
    }


def compare(db, candidate, key_query, parameters, target, rounds):
    db.execute("CREATE TEMP TABLE prefix_trial (LIKE catalog.short_prefix_winners INCLUDING ALL)")
    db.execute("CREATE TEMP TABLE prefix_expected (LIKE catalog.short_prefix_winners INCLUDING ALL)")
    build(db, candidate, "control", key_query, parameters)
    db.execute("INSERT INTO pg_temp.prefix_expected TABLE pg_temp.prefix_trial")
    with target.open("w") as records:
        for round_number in range(rounds):
            order = ("control", "analyzed", "sharded")
            if round_number % 2:
                order = order[::-1]
            for variant in order:
                result = build(db, candidate, variant, key_query, parameters)
                assert difference(db) == 0, result
                records.write(json.dumps(result) + "\n")
                records.flush()
                print(json.dumps({k: v for k, v in result.items() if k != "plan"}), flush=True)
    db.execute("DROP TABLE pg_temp.prefix_trial, pg_temp.prefix_expected")


def edge_cases(db, work):
    db.execute("""
        CREATE TEMP TABLE prefix_cases (LIKE catalog.search_keys INCLUDING ALL);
        INSERT INTO prefix_cases
        SELECT 1, 'artists', '01000000-0000-4000-8000-000000000000', 'ab' || n, true
        FROM generate_series(1, 20) AS n;
        INSERT INTO prefix_cases
        SELECT 1, 'artists', '01000000-0000-4000-8000-000000000000', 'xy' || n, true
        FROM generate_series(1, 21) AS n;
        INSERT INTO prefix_cases
        SELECT 1, g, ('1' || lpad(to_hex(n), 7, '0') || '-0000-4000-8000-000000000000')::uuid,
               '夜風' || suffix, suffix <> 'credit'
        FROM generate_series(1, 25) AS n
        CROSS JOIN (VALUES ('artists'), ('songs')) AS groups(g)
        CROSS JOIN (VALUES (''), ('長'), ('credit')) AS keys(suffix);
        INSERT INTO prefix_cases
        SELECT 1, 'albums', 'ff000000-0000-4000-8000-000000000000', '夜風', true
    """)
    compare(
        db, 1, "INSERT INTO pg_temp.prefix_keys TABLE pg_temp.prefix_cases", (),
        work / "edges.jsonl", 1,
    )


def benchmark(sample, work, rounds):
    work.mkdir(parents=True)
    local = Local(work / "db", work / "unused", f"prefix-test-{uuid4().hex[:8]}", 57590)
    try:
        status = local.database()
        result = container(local, status, IMAGE, "full", sample, capture=True, memory="3g")
        (work / "import.log").write_text(result.stdout)
        with psycopg.connect(status["DB_URL"], autocommit=True) as db:
            # Creating a temporary relation initializes pg_temp for the test-only function.
            db.execute("CREATE TEMP TABLE prefix_session (unused integer)")
            db.execute(SHARDED.read_text())
            candidate = active(db)
            compare(
                db, candidate,
                "INSERT INTO pg_temp.prefix_keys SELECT * FROM catalog.search_keys WHERE generation_id = %s",
                (candidate,), work / "sample.jsonl", rounds,
            )
            edge_cases(db, work)
    finally:
        if (local.state / "supabase/config.toml").exists():
            run(*local.supabase, "stop", "--no-backup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    benchmark(args.sample.resolve(), args.work.resolve(), args.rounds)
