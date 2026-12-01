"""Smoke-test the seeded search RPC as an anonymous local client."""

import json
import subprocess
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    status = json.loads(
        subprocess.check_output(["supabase", "status", "--output", "json"])
    )
    base_url = status["API_URL"].rstrip("/")
    parsed = urlsplit(base_url)
    require(
        parsed.scheme in ("http", "https")
        and parsed.hostname in ("localhost", "127.0.0.1", "::1"),
        "Expected a loopback Supabase API URL.",
    )
    key = status["PUBLISHABLE_KEY"]
    require(key.startswith("sb_publishable_"), "Expected the local publishable key.")
    client = build_opener(ProxyHandler({}))

    def send(
        path: str, data: dict[str, Any] | None = None, *, profile: str | None = None
    ) -> tuple[int, Any]:
        headers = {"apikey": key, "Content-Type": "application/json"}
        if profile is not None:
            headers["Accept-Profile"] = profile
        body = None if data is None else json.dumps(data).encode()
        request = Request(f"{base_url}/rest/v1/{path}", data=body, headers=headers)
        try:
            with client.open(request, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    rpc = "rpc/search_catalog_v1"
    expected = {
        "Kid A": ("album", "e75c0549-ad55-39e3-8025-c72c5d4a3c5d"),
        "Everything in Its Right Place": (
            "song",
            "60bd9d53-01ff-4562-8058-eb44b3940317",
        ),
        "Violator (Deluxe)": ("album", "71f1482e-e63f-3b2c-811b-939f62708f2a"),
        "Black Sands": ("album", "f382cd44-9195-46ce-9362-dadbe16cefe9"),
    }
    for query, (kind, mbid) in expected.items():
        code, result = send(rpc, {"query_text": query})
        require(code == 200, f"Search failed for {query!r} with HTTP {code}.")
        require(
            any(
                hit["type"] == kind and hit["mbid"] == mbid for hit in result["results"]
            ),
            f"Missing {kind} match for {query!r}.",
        )

    code, result = send(rpc, {"query_text": "𠮷"})
    require(code == 200 and result == {"results": []}, "Short-query payload differed.")
    code, error = send(rpc, {"query_text": "𠮷" * 129})
    require(
        code == 400 and error.get("code") == "22023",
        "Expected the length validation error.",
    )
    code, error = send(rpc, {"query_text": 42})
    require(
        code == 400 and error.get("code") == "22023",
        "Expected the query type validation error.",
    )
    code, result = send(rpc, {"query_text": "Pink Floyd"})
    require(code == 200 and len(result["results"]) == 15, "Expected 15 ranked hits.")
    first, *related = result["results"]
    require(
        first["type"] == "artist" and first["display_name"] == "Pink Floyd",
        "Expected the exact artist first.",
    )
    require(
        any(hit["type"] == "song" for hit in related),
        "Expected recordings by this artist.",
    )
    code, error = send(rpc, {"query_text": "Kid A", "result_limit": None})
    require(
        code == 400 and error.get("code") == "22023",
        "Expected strict limit validation.",
    )
    code, _ = send("entities?select=mbid", profile="catalog")
    require(
        code == 406,
        f"Expected the private catalog schema to be unexposed, got HTTP {code}.",
    )

    print("Anonymous ranked search verified against the seed.")
    print(
        "The HTTP endpoint enforces query length and keeps the catalog schema private."
    )


if __name__ == "__main__":
    main()
