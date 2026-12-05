"""Reproduce the historical benchmark on the small development seed."""

import json
import sys

import psycopg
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
        disposable_stack(populated_upgrade=False) as (status, _, _),
        psycopg.connect(status["DB_URL"]) as db,
    ):
        for version in ("v1", "v2"):
            result = evaluate(db, corpus, version, "baseline")
            assert result["metrics"]["recall_at_25"] >= 2 / 3, result["metrics"]
            print(f"{version} benchmark reproduced: {json.dumps(result['metrics'])}", flush=True)


if __name__ == "__main__":
    main()
