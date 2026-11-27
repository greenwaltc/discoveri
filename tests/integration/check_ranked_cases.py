"""Run shared v2 examples in a private transaction on the disposable test database."""

from pathlib import Path

import psycopg
import yaml
from psycopg.types.json import Jsonb

FIXTURE = Path(__file__).resolve().parents[2] / "contracts/search/v2/examples.yaml"


def check_ranked_cases(db: psycopg.Connection) -> None:
    fixture = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
    with db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO catalog.generations (id, source) VALUES (-1, 'ranked fixture')"
        )
        for hit in fixture["catalog"]:
            db.execute(
                """INSERT INTO catalog.entities
                   (generation_id, group_name, mbid, display_name, subtype, artist_credit, aliases)
                   VALUES (-1, %s, %s, %s, %s, %s, %s)""",
                (
                    hit["type"] + "s",
                    hit["mbid"],
                    hit["display_name"],
                    hit["subtype"],
                    hit["artist_credit"],
                    fixture["aliases_by_mbid"].get(hit["mbid"], []),
                ),
            )
        db.execute("SELECT catalog.build_search_documents(-1)")
        db.execute("SET LOCAL ROLE anon")
        candidate = db.execute(
            """SELECT public.search_catalog_v2('"Beacon 1"')"""
        ).fetchone()
        assert candidate and not any(
            hit["mbid"].startswith("da110000-") for hit in candidate[0]["results"]
        ), "v2 exposed an unpublished candidate"
        db.execute("RESET ROLE")
        db.execute("UPDATE catalog.active_generation SET generation_id = -1")
        db.execute("SET LOCAL ROLE anon")
        for case in fixture["cases"]:
            request = case["request"]
            params = [Jsonb(request["query_text"])]
            if "result_limit" in request:
                params.append(Jsonb(request["result_limit"]))
            placeholders = ", ".join(["%s"] * len(params))
            actual = db.execute(
                f"SELECT public.search_catalog_v2({placeholders})", params
            ).fetchone()
            assert actual and actual[0] == case["response"], case["name"]
