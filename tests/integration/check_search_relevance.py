"""Reproduce the historical benchmark on the small development seed."""

import json
import sys

import psycopg
from check_canonical_search import SEARCH
from check_canonical_stage import IMPORT, REDIRECTS
from check_search_rpc import ROOT, disposable_stack

sys.path.insert(0, str(ROOT / "tests/performance"))
from search_relevance import evaluate

CASES = [
    ("known-artist", "Emancipator", "artist", "aa1d4315-5246-42b2-b62b-f997d046d8b2"),
    ("same-title-album", "Kid A", "album", "e75c0549-ad55-39e3-8025-c72c5d4a3c5d"),
    ("exact-song", "Greenland Emancipator", "song", "9fae3570-3ec3-46d4-a90b-3b0443e19137"),
]


def main():
    corpus = {
        "cases": [
            {"id": id, "family": id, "query": query, "type": kind, "slice": id,
             "acceptable_mbids": [mbid]}
            for id, query, kind, mbid in CASES
        ],
        "baseline_recording_redirects": {},
    }
    with (
        disposable_stack(populated_upgrade=False, extra_migrations=(IMPORT, REDIRECTS, SEARCH)) as (status, _, _),
        psycopg.connect(status["DB_URL"]) as db,
    ):
        for mode in ("baseline", "canonical"):
            if mode == "baseline":
                with db.transaction(force_rollback=True):
                    db.execute("DELETE FROM catalog.published_canonical WHERE generation_id = 1")
                    check_mode(db, corpus, mode)
            else:
                check_mode(db, corpus, mode)


def check_mode(db, corpus, mode):
    for version in ("v1", "v2"):
        result = evaluate(db, corpus, version, mode)
        assert result["metrics"]["recall_at_25"] >= 2 / 3, result["metrics"]
        print(f"{mode} {version} benchmark reproduced: {json.dumps(result['metrics'])}", flush=True)


if __name__ == "__main__":
    main()
