"""Check a bounded real catalog and official redirects on disposable Supabase."""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from search_relevance import JUDGMENTS, evaluate

from catalog_relational_worker.canonical import stage
from catalog_relational_worker.projection import add_scope_targets
from catalog_relational_worker.transfer import matches

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from check_canonical_search import SEARCH, results
from check_canonical_stage import IMPORT, REDIRECTS
from check_search_rpc import ROOT, disposable_stack, send

SAMPLE = 2
PORTISHEAD = "8f6bd1e4-fbe1-4f50-aa9b-94c450ec0f11"
DUMMY = "48140466-cff6-3222-bd55-63c27e43190d"
BISCUIT_SOURCE = "1085a06a-c006-48a3-8a8a-4d0acd947996"
BISCUIT_TARGET = "5efc1689-a6e8-45d3-a481-774be58e8b59"


def sample_ids(source, generation, corpus, excluded_competitors):
    groups = {"artists": {PORTISHEAD}, "albums": {DUMMY}, "songs": {BISCUIT_SOURCE, BISCUIT_TARGET}}
    for case in corpus["cases"]:
        groups[case["type"] + "s"].update(case["source_mbids"] + case["acceptable_mbids"])
    groups["songs"].update(corpus["baseline_recording_redirects"])
    if groups["songs"].intersection(excluded_competitors):
        raise ValueError("The rehearsal cannot exclude a pinned recording")
    for group, ids in groups.items():
        # Include exact-name competitors, capped per name to bound short/common titles.
        rivals = source.execute("""
            SELECT DISTINCT k.mbid::text
            FROM (SELECT DISTINCT lower(extensions.unaccent(normalize(display_name, NFC))) AS name
                  FROM catalog.entities WHERE generation_id = %s AND group_name = %s
                    AND mbid = ANY(%s::uuid[])) AS titles
            CROSS JOIN LATERAL (
                SELECT mbid FROM catalog.search_keys
                WHERE generation_id = %s AND group_name = %s AND search_key = titles.name AND entity_name
                ORDER BY mbid LIMIT 20
            ) AS k
        """, (generation, group, sorted(ids), generation, group)).fetchall()
        ids.update(row[0] for row in rivals if group != "songs" or row[0] not in excluded_competitors)
    return groups


def insert_rows(db, table, columns, rows):
    with db.cursor().copy(sql.SQL("COPY catalog.{} ({}) FROM STDIN").format(
        sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns)),
    )) as copy:
        for row in rows:
            copy.write_row((SAMPLE, *row))


def transfer_sample(source, db, generation, corpus, archive, excluded_competitors):
    groups = sample_ids(source, generation, corpus, excluded_competitors)
    db.execute("CREATE TEMP TABLE selected_recordings (gid uuid PRIMARY KEY)")
    db.execute("CREATE TEMP TABLE canonical_scope_targets (mbid uuid PRIMARY KEY)")
    db.execute("INSERT INTO selected_recordings SELECT unnest(%s::uuid[])", (sorted(groups["songs"]),))
    expanded = add_scope_targets(db, archive)
    groups["songs"].update(row[0] for row in db.execute("SELECT mbid::text FROM canonical_scope_targets"))
    print(f"Resolved {expanded} recording destinations for the sample", flush=True)

    credits = []
    official = []
    for group in ("albums", "songs"):
        ids = sorted(groups[group])
        credited = source.execute("""
            SELECT group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase
            FROM catalog.artist_credits
            WHERE generation_id = %s AND group_name = %s AND entity_mbid = ANY(%s::uuid[])
        """, (generation, group, ids)).fetchall()
        credits.extend(credited)
        groups["artists"].update(str(row[3]) for row in credited)
        official.extend(source.execute("""
            SELECT group_name, mbid FROM catalog.official_release_entities
            WHERE generation_id = %s AND group_name = %s AND mbid = ANY(%s::uuid[])
        """, (generation, group, ids)).fetchall())

    counts = {}
    editions = set()
    for group, ids in groups.items():
        rows = source.execute("""
            SELECT group_name, mbid, display_name, subtype, artist_credit, aliases, artwork_release_mbid
            FROM catalog.entities WHERE generation_id = %s AND group_name = %s AND mbid = ANY(%s::uuid[])
        """, (generation, group, sorted(ids))).fetchall()
        counts[group] = len(rows)
        editions.update(str(row[-1]) for row in rows if row[-1] is not None)
        insert_rows(db, "entities", ("generation_id", "group_name", "mbid", "display_name",
                                     "subtype", "artist_credit", "aliases", "artwork_release_mbid"), rows)
    insert_rows(db, "artist_credits", ("generation_id", "group_name", "entity_mbid", "position",
                                       "artist_mbid", "credited_name", "join_phrase"), credits)
    insert_rows(db, "release_artwork_groups", ("generation_id", "release_mbid", "release_group_mbid"),
                source.execute("""SELECT release_mbid, release_group_mbid FROM catalog.release_artwork_groups
                    WHERE generation_id = %s AND release_mbid = ANY(%s::uuid[])""",
                    (generation, sorted(editions))))
    versions = source.execute("""
        SELECT mbid, flags FROM catalog.recording_versions
        WHERE generation_id = %s AND mbid = ANY(%s::uuid[])
    """, (generation, sorted(groups["songs"]))).fetchall()
    db.execute("""
        INSERT INTO catalog.release_contexts
            (generation_id, derivation, archive_digest, publication_revision, backfill, phase, version_count, selected)
        VALUES (%s, 1, %s, 0, false, 'ready', %s, true)
    """, (SAMPLE, corpus["core_sha256"], len(versions)))
    insert_rows(db, "official_release_entities", ("generation_id", "group_name", "mbid"), official)
    insert_rows(db, "recording_versions", ("generation_id", "mbid", "flags"), versions)
    return counts


def check_identity(status, revision, db):
    code, session = send(status, "/auth/v1/signup", {
        "email": "canonical-subset@example.net", "password": "Canonical-Subset-Check-42",
    })
    assert code == 200, code
    for version in ("v1", "v2"):
        rows = results(status, version, "Biscuit", 20)
        recordings = [row["mbid"] for row in rows if row["type"] == "song"]
        assert recordings.count(BISCUIT_TARGET) == 1 and BISCUIT_SOURCE not in recordings, rows
        assert (200, {"results": rows}) == send(status, f"/rest/v1/rpc/search_catalog_{version}",
            {"query_text": "Biscuit", "result_limit": 20}, session["access_token"])
        album = next(row for row in results(status, version, "Dummy", 20) if row["mbid"] == DUMMY)
        assert album["type"] == "album" and album.get("canonical_release_mbid"), album
        assert any(row["type"] == "artist" and row["mbid"] == PORTISHEAD
                   for row in results(status, version, "Portishead"))
    assert db.execute("""SELECT source_mbid::text FROM catalog.canonical_recordings
        WHERE revision_id = %s AND source_mbid = %s AND recording_mbid = %s""",
        (revision, BISCUIT_SOURCE, BISCUIT_TARGET)).fetchone() == (BISCUIT_SOURCE,)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, help="pinned official canonical archive")
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--exclude-competitor", action="append", type=UUID, default=[],
                        help="omit one unjudged recording competitor from the rehearsal sample")
    parser.add_argument("--preview", action="store_true", help="wait for Enter with the sample available to Flutter")
    args = parser.parse_args()
    corpus = json.loads(JUDGMENTS.read_text())
    if not matches(args.archive, corpus["canonical_sha256"]):
        parser.error("Canonical archive checksum does not match the frozen judgments")
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    source_status = json.loads(subprocess.check_output(["supabase", "status", "-o", "json"]))
    with (
        psycopg.connect(source_status["DB_URL"], options="-c default_transaction_read_only=on") as source,
        disposable_stack(populated_upgrade=False, extra_migrations=(IMPORT, REDIRECTS)) as (
            status, command, migrations,
        ),
        psycopg.connect(status["DB_URL"], autocommit=True) as db,
    ):
        source.execute("SET LOCAL statement_timeout = '90s'")
        pinned = source.execute("""
            SELECT g.id, g.source, r.files #>> '{archive,sha256}'
            FROM catalog.active_generation AS a JOIN catalog.generations AS g ON g.id = a.generation_id
            JOIN ingestion.runs AS r ON r.id = g.id
            WHERE a.singleton
        """).fetchone()
        if pinned is None or pinned[1:] != (corpus["core_snapshot"], corpus["core_sha256"]):
            parser.error("The local active catalog does not match the frozen core snapshot and checksum")
        generation, snapshot, core_digest = pinned
        db.execute("INSERT INTO catalog.generations(id, source) VALUES (%s, %s)", (SAMPLE, snapshot))
        db.execute("""
            INSERT INTO ingestion.runs(id, snapshot, mode, scope, pipeline, files, predecessor, revision, status)
            OVERRIDING SYSTEM VALUE VALUES (%s, %s, 'subset', 'frozen judgments', 'sample copy', %s, 1, 0, 'ready')
        """, (SAMPLE, snapshot, Jsonb({"archive": {"sha256": core_digest}})))
        excluded = {str(identifier) for identifier in args.exclude_competitor}
        counts = transfer_sample(source, db, generation, corpus, args.archive, excluded)
        source.rollback()
        print(f"Copied catalog rows by type: {counts}", flush=True)
        db.execute("SELECT catalog.build_search_documents(%s)", (SAMPLE,))
        db.execute("SELECT ingestion.publish(%s)", (SAMPLE,))
        corpus["cases"] = [case for case in corpus["cases"] if case["split"] == "held_out"]
        for version in ("v1", "v2"):
            record_score(db, corpus, version, "baseline", args.evidence_dir)
        before = results(status, "v2", "Biscuit", 20)
        shutil.copy(ROOT / "supabase/migrations" / SEARCH, migrations)
        subprocess.run(command + ["migration", "up"], check=True)
        assert results(status, "v2", "Biscuit", 20) == before
        revision = stage(db, SAMPLE, core_digest, corpus["canonical_sha256"], args.archive)
        audit = {"source_generation": generation, "sample_counts": counts, "excluded_competitors": sorted(excluded),
                 "canonical_revision": revision}
        (args.evidence_dir / "audit.json").write_text(json.dumps(audit, indent=2, default=str))
        print(json.dumps(audit, default=str), flush=True)
        assert revision["valid"], revision
        assert results(status, "v2", "Biscuit", 20) == before
        db.execute("SELECT ingestion.select_canonical(%s, NULL, %s)", (SAMPLE, revision["id"]))
        check_identity(status, revision["id"], db)
        for version in ("v1", "v2"):
            record_score(db, corpus, version, "canonical", args.evidence_dir)
        if args.preview:
            config = args.evidence_dir / "flutter.json"
            file = config.open("x")
            try:
                with file:
                    json.dump({"SUPABASE_URL": status["API_URL"],
                               "SUPABASE_PUBLISHABLE_KEY": status["PUBLISHABLE_KEY"]}, file)
                print(f"Flutter preview settings in {config}", flush=True)
                input("Press Enter to stop the real catalog sample.\n")
            except (EOFError, KeyboardInterrupt):
                pass
            finally:
                config.unlink(missing_ok=True)
    print("Real canonical subset checks passed.", flush=True)


def record_score(db, corpus, version, mode, directory):
    score = evaluate(db, corpus, version, mode)
    (directory / f"{mode}-{version}.json").write_text(json.dumps(score, ensure_ascii=False, indent=2))
    print(f"{mode} {version}: {score['metrics']}", flush=True)


if __name__ == "__main__":
    main()
