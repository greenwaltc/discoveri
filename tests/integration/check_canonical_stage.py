"""Exercise redirect archive, typed staging, and audit without changing the active catalog."""

import argparse
import hashlib
import io
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import psycopg
from check_search_rpc import disposable_stack
from psycopg.types.json import Jsonb

from catalog_relational_worker.canonical import MEMBERS, stage

IMPORT = "20261204000200_restore_relational_import.sql"
REDIRECTS = "20261204000300_canonical_redirects.sql"
CORE = "a" * 64
MANY = 20


def mbid(number):
    return str(UUID(int=number))


def setup_catalog(db, generation=2, extra=()):
    db.execute("INSERT INTO catalog.generations(id, source) VALUES (%s, '20261128-002205')",
               (generation,))
    db.execute("""
        INSERT INTO ingestion.runs(id, snapshot, mode, scope, pipeline, files, revision, status)
        OVERRIDING SYSTEM VALUE VALUES (%s, '20261128-002205', 'subset', 'fixture',
            'fixture', %s, 0, 'published')
    """, (generation, Jsonb({"archive": {"sha256": CORE}})))
    artists = [(generation, "artists", mbid(1000), "Fixture Artist", "Person", None, []),
               (generation, "artists", mbid(1001), "Fixture Artist", "Person", None, [])]
    albums = [(generation, "albums", mbid(i), "Fixture Album", "Album", "Fixture Artist", [])
              for i in (1100, 1101)]
    songs = [(generation, "songs", mbid(i),
              "Studio Anchor" if i == 1 else "Alternate Studio" if i == 2 else
              "Unmapped Same Title" if i in (40, 41) else "Recorded Take",
              "Recording", "Fixture Artist", ["Bridge Live"] if i < 3 + MANY and i >= 3 else
              ["Bridge Live"] if i >= 60 else [])
             for i in [1, 2, *range(3, 3 + MANY), 40, 41, *range(60, 74)]]
    with db.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO catalog.entities(generation_id,group_name,mbid,display_name,subtype,artist_credit,aliases)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
        """, artists + albums + songs + list(extra))
    db.execute("""
        INSERT INTO catalog.artist_credits
            (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
        SELECT generation_id, group_name, mbid, 1, %s, artist_credit, ''
        FROM catalog.entities WHERE generation_id = %s AND group_name IN ('songs','albums')
    """, (mbid(1000), generation))
    db.execute("INSERT INTO catalog.releases VALUES (%s, %s, %s, DEFAULT, 'Fixture Album', 'Official')",
               (generation, mbid(1200), mbid(1100)))
    db.execute("""
        INSERT INTO catalog.release_tracks
            (generation_id, release_mbid, medium_position, track_position, recording_mbid)
        VALUES (%s, %s, 1, 1, %s)
    """, (generation, mbid(1200), mbid(1)))
    db.execute("SELECT catalog.build_search_documents(%s)", (generation,))


def fixture_archive(root, name, recordings, releases=None):
    archive = root / f"{name}.tar.zst"
    with subprocess.Popen(["zstd", "-q", "-o", str(archive)], stdin=subprocess.PIPE) as encoder:
        with tarfile.open(fileobj=encoder.stdin, mode="w|") as tar:
            csv_rows = {
                "canonical_recording_redirect.csv": recordings,
                "canonical_release_redirect.csv": releases or [(mbid(1200), mbid(1200), mbid(1100))],
            }
            for filename, data in csv_rows.items():
                contents = MEMBERS[filename][1] + b"\n" + b"".join(
                    ",".join(row).encode() + b"\n" for row in data
                )
                member = tarfile.TarInfo(f"fixture/canonical/{filename}")
                member.size = len(contents)
                tar.addfile(member, io.BytesIO(contents))
        assert encoder.stdin is not None
        encoder.stdin.close()
        assert encoder.wait() == 0
    return archive


def stage_fixture(db, root, name, recordings, releases=None):
    archive = fixture_archive(root, name, recordings, releases)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    return archive, digest, stage(db, 2, CORE, digest, archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-archive", type=Path)
    args = parser.parse_args()
    with (
        disposable_stack(populated_upgrade=False, extra_migrations=(IMPORT, REDIRECTS)) as (status, _, _),
        psycopg.connect(status["DB_URL"], autocommit=True) as db,
        TemporaryDirectory() as work,
    ):
        root = Path(work)
        if args.real_archive:
            real_source = "1085a06a-c006-48a3-8a8a-4d0acd947996"
            real_target = "5efc1689-a6e8-45d3-a481-774be58e8b59"
            real_rows = [(2, "songs", id, "Biscuit", "Recording", "Portishead", [])
                         for id in (real_source, real_target)]
        else:
            real_rows = []
        setup_catalog(db, extra=real_rows)
        rows = [(mbid(3), mbid(2), ""), (mbid(2), mbid(1), mbid(1200)),
                (mbid(1), mbid(1), mbid(1200)), (mbid(3), mbid(2), "")]
        archive, digest, first = stage_fixture(db, root, "chain", rows)
        assert first["valid"] and first["audit"]["nonself_maps"] == 2, first
        assert first["audit"]["self_maps"] == 1 and first["audit"]["unmapped"] > 0
        assert stage(db, 2, CORE, digest, archive) == first
        assert db.execute("""
            SELECT recording_mbid::text FROM catalog.canonical_recordings
            WHERE revision_id = %s AND source_mbid = %s
        """, (first["id"], mbid(3))).fetchone() == (mbid(1),)
        try:
            stage(db, 2, CORE, "0" * 64, archive)
        except ValueError as error:
            assert "SHA-256" in str(error)
        else:
            raise AssertionError("An invalid checksum passed")
        for name, problem, audit in (
            ("dangling", [(mbid(3), mbid(9900), "")], "missing_targets"),
            ("cycle", [(mbid(3), mbid(4), ""), (mbid(4), mbid(3), "")], "invalid_paths"),
            ("conflict", [(mbid(3), mbid(4), ""), (mbid(3), mbid(5), "")], "recording_conflicts"),
        ):
            _, _, bad = stage_fixture(db, root, name, problem)
            assert not bad["valid"] and bad["audit"][audit] > 0, bad
            assert bad["id"] != first["id"]
        assert db.execute("SELECT generation_id FROM catalog.active_generation").fetchone() == (1,)
        if args.real_archive:
            observed = stage(
                db, 2, CORE,
                "0225d011c3fbde3b1bd0f7407510a0252dacabacf74d696174587495fff16c66",
                args.real_archive,
            )
            assert observed["valid"], observed
            assert db.execute("""
                SELECT recording_mbid::text FROM catalog.canonical_recordings
                WHERE revision_id = %s AND source_mbid = %s
            """, (observed["id"], real_source)).fetchone() == (real_target,)
            print(f"Official archive audit: {observed['audit']}", flush=True)
    print("Canonical archive stage checks passed.", flush=True)


if __name__ == "__main__":
    main()
