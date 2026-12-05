"""Verify ordered search responses and short-prefix reuse on a disposable database."""

from pathlib import Path

import psycopg
import yaml
from psycopg.types.json import Jsonb

FIXTURE = Path(__file__).resolve().parents[2] / "contracts/search/examples/ranked.yaml"


def load_parallel_fixture(db: psycopg.Connection, name: str, generation: int) -> list[dict]:
    fixture = yaml.safe_load(FIXTURE.with_name(f"{name}.yaml").read_text(encoding="utf-8"))
    db.execute("INSERT INTO catalog.generations (id, source) VALUES (%s, %s)", (generation, name))
    for hit in fixture["catalog"]:
        db.execute(
            """INSERT INTO catalog.entities
               (generation_id, group_name, mbid, display_name, subtype, artist_credit, aliases,
                artwork_release_mbid)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (generation, hit["type"] + "s", hit["mbid"], hit["display_name"], hit["subtype"],
             hit["artist_credit"], fixture["aliases_by_mbid"].get(hit["mbid"], []),
             hit.get("artwork_release_mbid")),
        )
        if "artwork_release_group_mbid" in hit:
            db.execute(
                """INSERT INTO catalog.release_artwork_groups
                   (generation_id, release_mbid, release_group_mbid) VALUES (%s, %s, %s)""",
                (generation, hit["artwork_release_mbid"], hit["artwork_release_group_mbid"]),
            )
    groups = {hit["mbid"]: hit["type"] + "s" for hit in fixture["catalog"]}
    for mbid, credits in fixture.get("credits_by_mbid", {}).items():
        for position, credit in enumerate(credits, start=1):
            db.execute(
                """INSERT INTO catalog.artist_credits
                   (generation_id, group_name, entity_mbid, position, artist_mbid,
                    credited_name, join_phrase)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (generation, groups[mbid], mbid, position, credit["artist"]["mbid"],
                 credit["credited_name"], credit["join_phrase"]),
            )
    db.execute("SELECT catalog.build_search_documents(%s)", (generation,))
    return fixture["cases"]


def check_artist_title_fields(db: psycopg.Connection) -> None:
    assert db.execute(
        """SELECT name_fields::text[], credit_fields::text[], candidate_terms @@
                  plainto_tsquery('pg_catalog.simple', 'echo harbor')
           FROM catalog.ranking_documents WHERE generation_id = -2
             AND mbid = 'bc120000-1111-4111-8111-000000000092'"""
    ).fetchone() == (["'harbor':1"], ["'glass':1", "'echo':1"], True)
    assert db.execute(
        """SELECT name_fields::text[] FROM catalog.ranking_documents
           WHERE generation_id = -2 AND mbid = 'bc120000-1111-4111-8111-000000000090'"""
    ).fetchone() == (["'a':2 'kid':1", "'gleaming':1"],)


def check_artist_title_rank(db: psycopg.Connection) -> None:
    with db.transaction(force_rollback=True):
        cases = load_parallel_fixture(db, "artist-title", -2)
        check_artist_title_fields(db)
        db.execute("UPDATE catalog.active_generation SET generation_id = -2")
        for role in ("anon", "authenticated"):
            db.execute(psycopg.sql.SQL("SET LOCAL ROLE {}").format(psycopg.sql.Identifier(role)))
            assert db.execute("""SELECT
                has_table_privilege(current_user, 'catalog.ranking_documents', 'SELECT'),
                has_table_privilege(current_user, 'catalog.ranking_revisions', 'SELECT')
            """).fetchone() == (False, False)
            for case in cases:
                for version in ("v1", "v2"):
                    actual = search(db, case["request"], version)
                    assert actual == case[version], (role, version, case["name"], actual)
            db.execute("RESET ROLE")
        # A retained generation or a partially built revision uses the full legacy ranking.
        db.execute("UPDATE catalog.ranking_revisions SET selected = false WHERE generation_id = -2")
        db.execute("SET LOCAL ROLE anon")
        for case in cases:
            assert search(db, case["request"], "v2") == case["v1"], case["name"]


def check_text_quality(db: psycopg.Connection, v2_expected: str = "v2") -> None:
    with db.transaction(force_rollback=True):
        cases = load_parallel_fixture(db, "text-quality", -3)
        db.execute("UPDATE catalog.active_generation SET generation_id = -3")
        db.execute("SET LOCAL ROLE anon")
        for case in cases:
            for version, expected in (("v1", "v1"), ("v2", v2_expected)):
                actual = search(db, case["request"], version)
                assert actual == case[expected], (case["name"], version, actual)
        db.execute("RESET ROLE")
        db.execute("UPDATE catalog.ranking_revisions SET selected = false WHERE generation_id = -3")
        db.execute("SET LOCAL ROLE anon")
        for case in cases:
            assert search(db, case["request"], "v2") == case["v1"], case["name"]


def check_filled_tier_skips_scoring(db: psycopg.Connection) -> None:
    with db.transaction(force_rollback=True):
        load_parallel_fixture(db, "text-quality", -3)
        db.execute("UPDATE catalog.active_generation SET generation_id = -3")
        # A full exact tier must complete even when full-text scoring is unavailable.
        db.execute(
            """REVOKE EXECUTE ON FUNCTION catalog.title_match_span(tsvector, tsquery, tsquery, tsvector[])
               FROM catalog_search_reader"""
        )
        db.execute("SET LOCAL ROLE anon")
        request = {"query_text": "night signals", "result_limit": 2}
        legacy = search(db, request)
        assert len(legacy["results"]) == 2
        assert search(db, request, "v2") == legacy
        try:
            with db.transaction():
                search(db, {"query_text": "night signals", "result_limit": 3}, "v2")
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("A free result slot should reach full-text scoring")


def check_release_rank(db: psycopg.Connection) -> None:
    fixture = yaml.safe_load(FIXTURE.with_name("release-context.yaml").read_text(encoding="utf-8"))
    with db.transaction(force_rollback=True):
        cases = load_parallel_fixture(db, "release-context", -4)
        db.execute(
            """INSERT INTO catalog.release_contexts
               (generation_id, derivation, archive_digest, publication_revision, backfill, phase, selected)
               VALUES (-4, 1, 'fixture', 0, false, 'ready', true)"""
        )
        for hit in fixture["official"]:
            db.execute(
                """INSERT INTO catalog.official_release_entities (generation_id, group_name, mbid)
                   VALUES (-4, %s, %s)""", (hit["type"] + "s", hit["mbid"]),
            )
        db.execute("""
            INSERT INTO catalog.recording_versions (generation_id, mbid, flags)
            SELECT e.generation_id, e.mbid, q.flags FROM catalog.entities AS e
            CROSS JOIN LATERAL (
                SELECT bit_or(catalog.version_flags(name)) AS flags
                FROM unnest(ARRAY[e.display_name] || e.aliases) AS n(name)
            ) AS q WHERE generation_id = -4 AND group_name = 'songs' AND q.flags <> 0
        """)
        db.execute("UPDATE catalog.active_generation SET generation_id = -4")
        db.execute("SET LOCAL ROLE anon")
        for case in cases:
            actual = search(db, case["request"], "v2")
            assert actual == case["v2"], (case["name"], actual)
        db.execute("RESET ROLE")
        db.execute("UPDATE catalog.release_contexts SET selected = false WHERE generation_id = -4")
        db.execute("SET LOCAL ROLE anon")
        for case in cases:
            assert search(db, case["request"], "v2") == case["guide_2_v2"], case["name"]


def check_discovery_rank(db: psycopg.Connection) -> None:
    with db.transaction(force_rollback=True):
        db.execute("INSERT INTO catalog.generations (id, source) VALUES (-5, 'discovery fixture')")
        db.execute("""
            INSERT INTO catalog.entities (generation_id, group_name, mbid, display_name, subtype, artist_credit)
            SELECT -5, group_name, lpad(to_hex(id), 32, '0')::uuid, title, subtype, credit
            FROM (VALUES
                (1, 'artists', 'The Rolling Stones', 'Group', NULL),
                (2, 'artists', 'The Rolling Stones', 'Group', NULL),
                (3, 'artists', 'Depeche Mode', 'Group', NULL),
                (4, 'artists', 'Other Band', 'Group', NULL),
                (5, 'artists', 'Violator', 'Group', NULL),
                (10, 'albums', 'Violator', 'Album', 'Depeche Mode'),
                (11, 'albums', 'Violator', 'Album', 'Other Band'),
                (12, 'albums', 'Rolling Stones', 'Album', 'The Rolling Stones'),
                (13, 'albums', 'Violator', 'Album', 'Depeche Mode'),
                (0, 'songs', 'Depeche Mode', 'Recording', 'Other Band'),
                (21, 'songs', 'Rolling Stones', 'Recording', 'Other Band'),
                (22, 'songs', 'Rolling Stones', 'Recording', 'Other Band'),
                (23, 'songs', 'Rolling Stones (Live)', 'Recording', 'Other Band'),
                (24, 'songs', 'Rolling Stones', 'Recording', 'Depeche Mode')
            ) AS fixture(id, group_name, title, subtype, credit)
        """)
        db.execute("""
            INSERT INTO catalog.artist_credits
                (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
            SELECT -5, e.group_name, e.mbid, 1, lpad(to_hex(f.artist), 32, '0')::uuid, e.artist_credit, ''
            FROM (VALUES (10, 3), (11, 4), (12, 2), (13, 3), (0, 4), (21, 4), (22, 4), (23, 4), (24, 3))
                AS f(entity, artist)
            JOIN catalog.entities AS e
              ON e.generation_id = -5 AND e.mbid = lpad(to_hex(f.entity), 32, '0')::uuid
        """)
        db.execute("""
            INSERT INTO catalog.release_artwork_groups (generation_id, release_mbid, release_group_mbid)
            SELECT -5, lpad(to_hex(100 + i), 32, '0')::uuid, lpad(to_hex(10), 32, '0')::uuid
            FROM generate_series(1, 24) AS fixture(i)
        """)
        db.execute("""
            INSERT INTO catalog.release_contexts
                (generation_id, derivation, archive_digest, publication_revision, backfill, phase, selected)
            VALUES (-5, 1, 'fixture', 0, false, 'ready', true)
        """)
        db.execute("""
            INSERT INTO catalog.official_release_entities
            SELECT generation_id, group_name, mbid
            FROM catalog.entities WHERE generation_id = -5 AND mbid IN (
                lpad(to_hex(10), 32, '0')::uuid, lpad(to_hex(11), 32, '0')::uuid, lpad(to_hex(22), 32, '0')::uuid
            )
        """)
        db.execute("SELECT catalog.build_search_documents(-5)")
        db.execute("UPDATE catalog.active_generation SET generation_id = -5")
        db.execute("SET LOCAL ROLE anon")

        def ids(query, version="v2"):
            return [int(hit["mbid"].replace("-", ""), 16) for hit in search(db, {"query_text": query}, version)["results"]]

        rolling = ids("Rolling Stones")
        assert rolling[0] == 2 and {12, 22, 23, 24}.issubset(rolling) and 21 not in rolling, rolling
        assert ids("The Rolling Stones")[0] == 2
        assert ids("Depeche Mode")[0] == 3 and ids("Depeche Mode", "v1")[0] == 0
        assert ids("Violator") == [10]
        assert ids("Violator Dep") == [10]
        assert ids("Violator Other") == [11]
        assert ids("Violator Dep", "v1") == []
        assert ids("Vi") == ids("Vi", "v1")


def load_ranked_fixture(db: psycopg.Connection) -> list[dict]:
    fixture = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    db.execute(
        "INSERT INTO catalog.generations (id, source) VALUES (-1, 'ranked fixture')"
    )

    def add(group, mbid, title, subtype, credit, aliases=(), artwork=None):
        db.execute(
            """INSERT INTO catalog.entities
               (generation_id, group_name, mbid, display_name, subtype, artist_credit,
                aliases, artwork_release_mbid)
               VALUES (-1, %s, %s, %s, %s, %s, %s, %s)""",
            (group, mbid, title, subtype, credit, list(aliases), artwork),
        )

    for hit in fixture["catalog"]:
        add(
            hit["type"] + "s",
            hit["mbid"],
            hit["display_name"],
            hit["subtype"],
            hit["artist_credit"],
            fixture["aliases_by_mbid"].get(hit["mbid"], []),
        )

    # The exact alias has the highest MBID and must lead despite its ID.
    mbid = "ef110000-1111-4111-8111-{:012}".format
    add("artists", mbid(99), "Umbrella", "Group", None, ["Rai"])
    add("albums", mbid(1), "Rain album", "Album", "Local")
    for n in range(1, 23):
        add(
            "songs",
            mbid(n),
            f"Rain {n}",
            "Recording",
            "Rai Credit",
            [f"Rain alias {n}a", f"Rain alias {n}b"],
            mbid(998) if n == 1 else None,
        )
    add("songs", mbid(90), "The rai", "Recording", "Local")
    # Expensive in raw keys, even with only one distinct identity.
    add("artists", mbid(91), "%_!", "Group", None, [f"%_!{n}" for n in range(21)])
    add("artists", mbid(92), "𠮷æ", "Group", None, [f"𠮷æ name {n}" for n in range(21)])
    add("songs", mbid(94), "Another lim", "Recording", "Local")
    add("artists", mbid(93), "Limit case prefix", "Group", None)
    for n in range(30, 44):
        add("artists", mbid(n), "Limit case", "Group", None, [f"Limit case alias {n}"])
    db.execute("SELECT catalog.build_search_documents(-1)")
    cases = list(fixture["cases"])
    for query in (
        "ra",
        "rai",
        "Rái",
        "Ra\u0301i",
        "Li\u0301m",
        "%_",
        "%_!",
        "𠮷æ",
        "𠮷",
        "𠮷夜",
        "𠮷" * 128,
        "Ra!",
        "Limit case",
        "  ",
        "Rain alias",
        "Raain",
    ):
        for limit in (0, 1, 15, 20, 21):
            cases.append(
                {
                    "name": f"{query!r} limit {limit}",
                    "request": {"query_text": query, "result_limit": limit},
                }
            )
    return cases


def search(db: psycopg.Connection, request: dict, version: str = "v1") -> dict:
    query = Jsonb(request["query_text"])
    function = psycopg.sql.Identifier(f"search_catalog_{version}")
    if "result_limit" in request:
        result = db.execute(
            psycopg.sql.SQL("SELECT public.{}(%s, %s)").format(function),
            (query, Jsonb(request["result_limit"])),
        ).fetchone()
    else:
        result = db.execute(psycopg.sql.SQL("SELECT public.{}(%s)").format(function), (query,)).fetchone()
    assert result
    return result[0]


def check_ranked_cases(db: psycopg.Connection) -> None:
    with db.transaction(force_rollback=True):
        cases = load_ranked_fixture(db)
        db.execute("SET LOCAL ROLE anon")
        candidate = search(db, {"query_text": "Rai"})
        assert not any(
            hit["mbid"].startswith("ef110000-") for hit in candidate["results"]
        )
        db.execute("RESET ROLE")

        prefix_counts = """
            SELECT prefix, count(*) FROM catalog.short_prefix_winners
            WHERE generation_id = -1 GROUP BY prefix
        """
        prefixes = dict(db.execute(prefix_counts))
        assert prefixes == {
            "%_": 1,
            "%_!": 1,
            "ra": 20,
            "rai": 20,
            "li": 15,
            "lim": 15,
            "𠮷a": 1,
            "𠮷ae": 1,
        }, prefixes
        db.execute("SELECT catalog.build_search_documents(-1)")
        assert dict(db.execute(prefix_counts)) == prefixes
        with db.transaction(force_rollback=True):
            db.execute(
                "UPDATE catalog.entities SET aliases = '{}' WHERE generation_id = -1 AND display_name = '%_!'"
            )
            db.execute("SELECT catalog.build_search_documents(-1)")
            assert "%_!" not in dict(db.execute(prefix_counts))

        db.execute("UPDATE catalog.active_generation SET generation_id = -1")
        db.execute("SET LOCAL ROLE anon")
        stored = {case["name"]: search(db, case["request"]) for case in cases}
        for case in cases:
            if "response" in case:
                assert stored[case["name"]] == case["response"], case["name"]
            if len(case["request"]["query_text"].strip()) < 4:
                assert search(db, case["request"], "v2") == stored[case["name"]], case["name"]
        rai = stored["'rai' limit 20"]["results"]
        assert len(rai) == 20
        assert [hit["type"] for hit in rai[:3]] == ["artist", "album", "song"]
        assert rai[0]["display_name"] == "Umbrella"
        assert rai[1]["mbid"] == rai[2]["mbid"] and rai[2]["artwork_release_mbid"]
        assert (
            stored["'Limit case' limit 15"]["results"][-1]["display_name"]
            == "Limit case prefix"
        )
        combined = search(db, {"query_text": "Li\u0301m", "result_limit": 20})[
            "results"
        ]
        assert any(hit["display_name"] == "Another lim" for hit in combined)

        db.execute("RESET ROLE")
        for prefix_filter in ("AND prefix = 'rai'", ""):
            db.execute(
                "DELETE FROM catalog.short_prefix_winners WHERE generation_id = -1 "
                + prefix_filter
            )
            db.execute("SET LOCAL ROLE anon")
            for case in cases:
                assert search(db, case["request"]) == stored[case["name"]], case["name"]
                if len(case["request"]["query_text"].strip()) < 4:
                    assert search(db, case["request"], "v2") == stored[case["name"]], case["name"]
            db.execute("RESET ROLE")
