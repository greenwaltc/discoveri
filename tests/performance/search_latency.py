"""Replay a fixed query mix against a local or staging Supabase Data API."""

import argparse
import http.client
import json
import math
import os
import subprocess
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import perf_counter
from urllib.parse import urlsplit

# Keep the same workload, including hard cases, for comparable runs.
QUERIES = (
    "Kid A",
    "ra",
    "rai",
    "Rain Song",
    "Björk",
    "Violator (Deluxe)",
    "Right Place",
    "Radiohead Kid A",
    "Jeff Buckley Hallelujah",
    "Radiohed",
    "zzxqpk",
)


def percentile95(values: list[float]) -> float | None:
    return sorted(values)[math.ceil(len(values) * 0.95) - 1] if values else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--condition", choices=("steady", "import"), required=True)
    parser.add_argument("--rpc-version", choices=("v1", "v2"), default="v1")
    parser.add_argument("--rounds", type=int, default=10, help="Query cycles per user")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Supply at least one round.")
    url = os.getenv("SUPABASE_URL")
    if url:
        key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
    else:
        local = json.loads(
            subprocess.check_output(["supabase", "status", "--output", "json"])
        )
        url, key = local["API_URL"], local["PUBLISHABLE_KEY"]
    endpoint = urlsplit(url)
    if endpoint.scheme == "https":
        connection = http.client.HTTPSConnection
    elif endpoint.scheme == "http" and endpoint.hostname in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        connection = http.client.HTTPConnection
    else:
        parser.error("Use a loopback HTTP or HTTPS Supabase URL.")
    path = f"{endpoint.path.rstrip('/')}/rest/v1/rpc/search_catalog_{args.rpc_version}"

    def replay(user: int) -> tuple[list[tuple[str, float]], Counter[str]]:
        samples = []
        errors = Counter()
        client = connection(endpoint.hostname, endpoint.port, timeout=10)
        try:
            for i in range(args.rounds * len(QUERIES)):
                query = QUERIES[(i + user) % len(QUERIES)]
                body = json.dumps({"query_text": query})
                start = perf_counter()
                try:
                    client.request(
                        "POST",
                        path,
                        body,
                        {"Content-Type": "application/json", "apikey": key},
                    )
                    reply = client.getresponse()
                    reply.read()
                    elapsed = (perf_counter() - start) * 1000
                    if reply.status == 200:
                        samples.append((query, elapsed))
                    else:
                        errors[str(reply.status)] += 1
                except (OSError, http.client.HTTPException) as error:
                    errors[type(error).__name__] += 1
                    client.close()
        finally:
            client.close()
        return samples, errors

    started = datetime.now(UTC)
    start = perf_counter()
    by_query = defaultdict(list)
    failures = Counter()
    with ThreadPoolExecutor(max_workers=20) as pool:
        for samples, errors in pool.map(replay, range(20)):
            for query, elapsed in samples:
                by_query[query].append(elapsed)
            failures.update(errors)
    duration = perf_counter() - start
    times = [ms for values in by_query.values() for ms in values]
    p95 = percentile95(times)
    print(
        json.dumps(
            {
                "condition": args.condition,
                "rpc_version": args.rpc_version,
                "started": started.isoformat(),
                "users": 20,
                "seconds": duration,
                "successes": len(times),
                "errors": failures,
                "requests_per_second": (len(times) + failures.total()) / duration,
                "p95_ms": p95,
                "p95_by_query_ms": {q: percentile95(v) for q, v in by_query.items()},
            },
            indent=2,
        )
    )
    return int(bool(failures) or p95 is None or p95 > 300)


if __name__ == "__main__":
    raise SystemExit(main())
