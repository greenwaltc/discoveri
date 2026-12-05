"""Verify published MusicBrainz identities through the public HTTP RPCs."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from catalog_relational_worker.projection import add_scope_targets
from check_canonical_stage import (
    IMPORT,
    MANY,
    REDIRECTS,
    fixture_archive,
    mbid,
    setup_catalog,
    stage_fixture,
)
from check_search_rpc import disposable_stack, send

SEARCH = "20261204000400_canonical_search.sql"


def results(status, version, query, limit=15):
    code, body = send(status, f"/rest/v1/rpc/search_catalog_{version}",
                      {"query_text": query, "result_limit": limit})
    assert code == 200, (code, body)
    rows = body["results"]
    assert len(rows) == len({(r["type"], r["mbid"]) for r in rows})
    return rows


def rows_for(status, version, query, limit, group, expected):
    actual = results(status, version, query, limit)
    assert {r["mbid"] for r in actual if r["type"] == group} == expected, actual


def main():
    with (
        disposable_stack(populated_upgrade=False, extra_migrations=(IMPORT, REDIRECTS, SEARCH)) as (status, _, _),
        psycopg.connect(status["DB_URL"], autocommit=True) as db,
        TemporaryDirectory() as work,
    ):
        db.execute("""
            CREATE TEMP TABLE canonical_scope_targets (mbid uuid PRIMARY KEY);
            CREATE TEMP VIEW selected_recordings AS SELECT
                '00000000-0000-0000-0000-000000000003'::uuid AS gid;
        """)
        closure = fixture_archive(Path(work), "scope-closure", [
            (mbid(3), mbid(2), ""),
            (mbid(2), mbid(1), ""),
        ])
        assert add_scope_targets(db, closure) == 2
        assert db.execute("""
            SELECT mbid::text FROM canonical_scope_targets ORDER BY mbid
        """).fetchall() == [(mbid(1),), (mbid(2),)]
        setup_catalog(db)
        db.execute("UPDATE catalog.active_generation SET generation_id=2 WHERE singleton")
        variants = list(range(3, 3 + MANY))
        before = results(status, "v1", "Bridge Live")
        assert any(row["mbid"] == mbid(3) for row in before)
        _, _, revision = stage_fixture(
            db, Path(work), "canonical", [(mbid(i), mbid(1), mbid(1200)) for i in variants],
        )
        assert revision["valid"], revision
        assert results(status, "v1", "Bridge Live") == before
        first = revision["id"]
        db.execute("SELECT ingestion.select_canonical(2, NULL, %s)", (first,))
        for version in ("v1", "v2"):
            found = results(status, version, "Bridge Live")
            expected = {mbid(1), *(mbid(i) for i in range(60, 74))}
            assert {row["mbid"] for row in found} == expected, found
            assert found[0]["mbid"] == mbid(1) and found[0]["display_name"] == "Studio Anchor"
            assert found[0]["artist_credit"] == "Fixture Artist"
            assert results(status, version, "Bridge Live", 1)[0] == found[0]
            assert results(status, version, "Bridge Live", 20) == found
            assert results(status, version, "Studio Anchor")[0] == found[0]
            assert results(status, version, "Br", 20) == found
            rows_for(status, version, "Unmapped Same Title", 20, "song", {mbid(40), mbid(41)})
            rows_for(status, version, "Fixture Album", 20, "album", {mbid(1100), mbid(1101)})
            rows_for(status, version, "Fixture Artist", 20, "artist", {mbid(1000), mbid(1001)})
            assert next(row for row in results(status, version, "Fixture Album")
                        if row["mbid"] == mbid(1100))["canonical_release_mbid"] == mbid(1200)
        _, _, revision = stage_fixture(
            db, Path(work), "alternate", [(mbid(i), mbid(2), "") for i in variants],
        )
        assert revision["valid"]
        second = revision["id"]

        def get_variant(_):
            found = results(status, "v2", "Bridge Live")
            assert len(found) == 15
            assert found[0]["mbid"] in (mbid(1), mbid(2))
            assert found[0]["display_name"] in ("Studio Anchor", "Alternate Studio")
            assert all(row["mbid"] not in {mbid(i) for i in variants} for row in found)

        with ThreadPoolExecutor(max_workers=4) as pool:
            readers = list(pool.map(get_variant, range(4)))
            db.execute("SELECT ingestion.select_canonical(2, %s, %s)", (first, second))
            assert results(status, "v2", "Bridge Live")[0]["mbid"] == mbid(2)
            later = [pool.submit(get_variant, i) for i in range(20)]
            db.execute("SELECT ingestion.select_canonical(2, %s, %s)", (second, first))
            for reader in later:
                reader.result()
            assert readers == [None] * 4
        assert results(status, "v2", "Bridge Live")[0]["mbid"] == mbid(1)
        assert db.execute("""
            SELECT recording_mbid::text FROM catalog.release_tracks WHERE generation_id=2
        """).fetchone() == (mbid(1),)
        assert db.execute("SELECT count(*) FROM catalog.artist_credits WHERE generation_id=2").fetchone()[0] > 30
        db.execute("INSERT INTO catalog.generations(id, source) VALUES (3, 'no canonical revision')")
        try:
            db.execute("SELECT ingestion.switch_active(3)")
        except psycopg.errors.RaiseException as error:
            assert "validated revision" in str(error)
        else:
            raise AssertionError("Canonical search reverted to a generation without a validated revision")
    print("Canonical search HTTP checks passed.", flush=True)


if __name__ == "__main__":
    main()
