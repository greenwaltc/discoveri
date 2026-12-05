"""Measure frozen MusicBrainz judgments against a pinned, disposable catalog."""

import argparse
import json
import os
import subprocess
from collections import defaultdict
from pathlib import Path
from statistics import mean

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

JUDGMENTS = Path(__file__).with_name("musicbrainz-search-judgments.json")


def baseline_diagnostic(db: psycopg.Connection) -> None:
    """Lift the historic result cap in private copies of the actual retrieval functions."""
    db.execute("SELECT extensions.show_trgm('search')")
    for name, signature in (
        ("ranked_hits", "text,integer,boolean"),
        ("discovery_hits", "text,integer"),
    ):
        result = db.execute(
            "SELECT pg_get_functiondef(%s::regprocedure)", (f"catalog.{name}({signature})",)
        ).fetchone()
        assert result is not None
        body = result[0].replace(f"FUNCTION catalog.{name}(", f"FUNCTION pg_temp.{name}(", 1)
        body = body.replace("catalog.ranked_hits(query_text, result_limit, false)",
                            "pg_temp.ranked_hits(query_text, result_limit, false)")
        body = body.replace("greatest(1, least(result_limit, 20))", "result_limit")
        if name == "ranked_hits":
            # Short-prefix winners are capped and mixed across types.
            body = body.replace(
                "IF char_length(trimmed) BETWEEN 2 AND 3 AND char_length(q) BETWEEN 2 AND 3 THEN",
                "IF false THEN",
            )
        else:
            # Album focus was a display rule. Observe other eligible candidates as well.
            body = body.replace("EXIT WHEN open_slots = 0 OR focused_album", "EXIT WHEN open_slots = 0")
            body = body.replace("WHERE s.focus OR NOT EXISTS (SELECT FROM selected WHERE focus)", "")
        for alias in ("k", "d"):
            for generation in ("published_generation", "generation"):
                prefix = f"{alias}.generation_id = {generation}"
                body = body.replace(
                    prefix, f"{prefix} AND {alias}.group_name = current_setting('discoveri.judged_type')",
                )
        db.execute(body)


def search(db: psycopg.Connection, case: dict, version: str, canonical: bool, redirects: dict) -> dict:
    group = case["type"] + "s"
    query = case["query"]
    mixed = db.execute(
        sql.SQL("SELECT public.{}(%s)").format(sql.Identifier(f"search_catalog_{version}")),
        (Jsonb(query),),
    ).fetchone()[0]["results"]
    if canonical:
        # Roll back the savepoint so the private reader role cannot reach the next public RPC call.
        with db.transaction(force_rollback=True):
            db.execute("SET LOCAL ROLE catalog_search_reader")
            candidates = db.execute(
                "SELECT catalog.canonical_hits(%s, 25, %s, %s)",
                (query, version == "v2", group),
            ).fetchone()[0]["results"]
    else:
        db.execute("SELECT set_config('discoveri.judged_type', %s, true)", (group,))
        if version == "v1":
            candidates = db.execute(
                "SELECT pg_temp.ranked_hits(%s, 2147483647, false)", (query,),
            ).fetchone()[0]["results"]
        else:
            candidates = db.execute(
                "SELECT pg_temp.discovery_hits(%s, 2147483647)", (query,),
            ).fetchone()[0]["results"]

    def resolve(row):
        identity = row["mbid"]
        return redirects.get(identity, identity) if row["type"] == "song" else identity

    distinct = list(dict.fromkeys(resolve(row) for row in candidates if row["type"] == case["type"]))
    acceptable = set(case["acceptable_mbids"])
    rank = next((i for i, row in enumerate(mixed, 1)
                 if row["type"] == case["type"] and resolve(row) in acceptable), None)
    return {
        "id": case["id"], "family": case["family"], "type": case["type"], "slice": case["slice"],
        "recall": int(bool(acceptable.intersection(distinct[:25]))), "rank": rank,
        "must_pass": case.get("must_pass_rank"),
        "ordered_mixed": [[row["type"], row["mbid"]] for row in mixed],
        "ordered_typed": distinct[:25],
    }


def metrics(rows: list[dict]) -> dict:
    families = defaultdict(list)
    for row in rows:
        families[row["family"]].append(row)
    return {
        "queries": len(rows),
        "families": len(families),
        "recall_at_25": mean(mean(row["recall"] for row in group) for group in families.values()),
        "mrr_at_15": mean(
            mean(1 / row["rank"] if row["rank"] else 0 for row in group) for group in families.values()
        ),
        "must_pass_failures": [row["id"] for row in rows if row["must_pass"] is not None and (
            row["rank"] is None or row["rank"] > row["must_pass"]
        )],
    }


def evaluate(db: psycopg.Connection, corpus: dict, version: str, mode: str) -> dict:
    with db.transaction(force_rollback=True):
        db.execute("SET LOCAL statement_timeout = '90s'")
        if mode == "baseline":
            baseline_diagnostic(db)
        first = [search(db, case, version, mode == "canonical",
                        corpus["baseline_recording_redirects"] if mode == "baseline" else {})
                 for case in corpus["cases"]]
        replay = [search(db, case, version, mode == "canonical",
                         corpus["baseline_recording_redirects"] if mode == "baseline" else {})
                  for case in corpus["cases"]]
        if first != replay:
            raise ValueError("Repeated scoring returned different identities or order")
    summary = {}
    for dimension in ("type", "slice"):
        summary[dimension] = {
            value: metrics([row for row in first if row[dimension] == value])
            for value in sorted({row[dimension] for row in first})
        }
    return {"mode": mode, "version": version, "metrics": metrics(first), "breakdown": summary, "rows": first}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("baseline", "canonical"), required=True)
    parser.add_argument("--version", choices=("v1", "v2"), default="v2")
    parser.add_argument("--split", choices=("held_out", "reserve"), default="held_out")
    parser.add_argument("--judgments", type=Path, default=JUDGMENTS)
    args = parser.parse_args()
    corpus = json.loads(args.judgments.read_text())
    corpus["cases"] = [row for row in corpus["cases"] if row["split"] == args.split]
    if not corpus["cases"]:
        parser.error("No judgments in the requested split")
    dsn = os.environ.get("RELATIONAL_DATABASE_URL")
    if not dsn:
        parser.error("Set RELATIONAL_DATABASE_URL for the disposable evaluation database")
    with psycopg.connect(dsn) as db:
        active = db.execute("""
            SELECT g.source, g.id, r.files #>> '{archive,sha256}'
            FROM catalog.active_generation AS a JOIN catalog.generations AS g
            ON g.id = a.generation_id LEFT JOIN ingestion.runs AS r ON r.id = g.id
            WHERE a.singleton
        """).fetchone()
        if active is None:
            parser.error("Publish the pinned evaluation catalog before scoring")
        if corpus.get("core_snapshot") and active[0] != corpus["core_snapshot"]:
            parser.error("The active catalog differs from the pinned judgment snapshot")
        if corpus.get("core_sha256") and active[2] != corpus["core_sha256"]:
            parser.error("The active catalog digest differs from the pinned judgment core digest")
        if args.mode == "canonical" and corpus.get("canonical_sha256"):
            revision = db.execute("""
                SELECT c.archive_digest FROM catalog.published_canonical AS p
                JOIN catalog.canonical_revisions AS c ON c.id = p.revision_id
                WHERE p.generation_id = %s
            """, (active[1],)).fetchone()
            if revision != (corpus["canonical_sha256"],):
                parser.error("The active canonical revision differs from the pinned judgment digest")
        output = evaluate(db, corpus, args.version, args.mode)
    output["input"] = {
        "core_snapshot": active[0], "generation": active[1], "core_sha256": active[2],
        "canonical_sha256": corpus.get("canonical_sha256"),
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
