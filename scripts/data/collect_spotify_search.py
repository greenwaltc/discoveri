"""Collect Spotify Web API rankings for the Discoveri reference queries."""

import argparse
import base64
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE = Path(__file__).resolve().with_name("search-surface.json")
DEFAULT_CREDENTIALS = ROOT / ".local/spotify_apps/discovery_dev"
OBSERVATION_KEY = "spotify_web_api"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SEARCH_URL = "https://api.spotify.com/v1/search"
KINDS = (("albums", "album"), ("artists", "artist"), ("tracks", "song"))
RESULTS_PER_TYPE = 5
MIN_REQUEST_INTERVAL = 1.0
MAX_ATTEMPTS = 4


class CollectionError(Exception):
    """An operational error with a safe message for the console."""


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log(severity, event, message, **attributes):
    print(json.dumps({
        "timestamp": utc_timestamp(),
        "severity": severity,
        "event_name": f"search.spotify_collection.{event}",
        "message": message,
        "resource": {"service.name": "spotify-search-collector", "deployment.environment.name": "development"},
        "attributes": attributes,
    }), file=sys.stderr, flush=True)


class Spotify:
    def __init__(self, credentials_dir):
        credentials = []
        for name in ("client_id", "client_secret"):
            path = credentials_dir / name
            try:
                value = path.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError) as exc:
                raise CollectionError(f"Cannot read Spotify credential file {path}") from exc
            if not value:
                raise CollectionError(f"Spotify credential file is empty: {path}")
            credentials.append(value)
        self.basic = base64.b64encode(":".join(credentials).encode()).decode("ascii")
        self.token = ""
        self.token_expires_at = 0.0
        self.next_request_at = 0.0

    def request_json(self, request):
        for attempt in range(MAX_ATTEMPTS):
            time.sleep(max(0.0, self.next_request_at - time.monotonic()))
            self.next_request_at = time.monotonic() + MIN_REQUEST_INTERVAL
            try:
                with urlopen(request, timeout=20) as response:
                    return json.load(response)
            except HTTPError as error:
                with error:
                    if error.code == 429:
                        retry_after = error.headers.get("Retry-After", "").strip()
                        try:
                            body = json.load(error)
                        except (ValueError, OSError):
                            body = {}
                        if isinstance(body, dict) and isinstance(body.get("error"), dict):
                            if body["error"].get("reason") == "QUOTA_EXCEEDED":
                                raise CollectionError("Spotify development quota exhausted") from error
                        delay = int(retry_after) if retry_after.isascii() and retry_after.isdecimal() else 30 * 2**attempt
                    elif 500 <= error.code < 600:
                        delay = 2**attempt
                    else:
                        raise
                    if attempt + 1 == MAX_ATTEMPTS:
                        raise CollectionError(f"Spotify HTTP {error.code} persisted after retries") from error
                    status = error.code
            except (URLError, TimeoutError, ConnectionError) as error:
                if attempt + 1 == MAX_ATTEMPTS:
                    raise CollectionError("Spotify network request failed after retries") from error
                delay = 2**attempt
                status = None
            log("WARN", "retry", "Waiting before retrying Spotify", retry_delay_s=delay, http_status=status)
            time.sleep(delay)

    def authenticate(self):
        request = Request(
            TOKEN_URL,
            data=b"grant_type=client_credentials",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        request.add_unredirected_header("Authorization", f"Basic {self.basic}")
        data = self.request_json(request)
        if not data.get("access_token") or not isinstance(data.get("expires_in"), int):
            raise CollectionError("Spotify returned an incomplete token response")
        self.token = data["access_token"]
        self.token_expires_at = time.monotonic() + max(0, data["expires_in"] - 30)

    def search(self, params):
        url = f"{SEARCH_URL}?{urlencode(params)}"
        for attempt in range(2):
            if time.monotonic() >= self.token_expires_at:
                self.authenticate()
            request = Request(url)
            request.add_unredirected_header("Authorization", f"Bearer {self.token}")
            try:
                return self.request_json(request)
            except HTTPError as error:
                if error.code != 401 or attempt:
                    raise
                self.token_expires_at = 0.0


def summarize(payload):
    sections = []
    for label, kind in KINDS:
        page = payload[label]
        results = []
        for rank, item in enumerate(page["items"], 1):
            if item is None:
                continue
            hit = {"rank": rank, "type": kind, "title": item["name"], "spotify_id": item["id"]}
            if url := item.get("external_urls", {}).get("spotify"):
                hit["url"] = url
            if artists := item.get("artists"):
                hit["artist_credit"] = ", ".join(artist["name"] for artist in artists)
            if kind == "album":
                hit["album_type"] = item.get("album_type")
            if kind == "song" and (album := item.get("album")):
                hit["album_title"] = album["name"]
            results.append(hit)
        if results:
            sections.append({"label": label, "results": results})
    return sections


def write_fixture(path, fixture):
    # Match the fixture's one-record-per-line layout for reviewable diffs.
    def compact(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            fields = []
            for key, value in fixture.items():
                if isinstance(value, list):
                    rows = ",\n".join("    " + compact(row) for row in value)
                    encoded = f"[\n{rows}\n  ]" if rows else "[]"
                else:
                    encoded = compact(value)
                fields.append(f"  {compact(key)}: {encoded}")
            temp.write("{\n" + ",\n".join(fields) + "\n}\n")
            temp.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def collect(path, credentials_dir, max_queries):
    fixture = json.loads(path.read_text(encoding="utf-8"))
    targets = [q for q in fixture["queries"] if not q["observations"].get(OBSERVATION_KEY)]
    targets = targets[:max_queries]
    log("INFO", "started", "Collecting Spotify search results", pending_count=len(targets))
    if not targets:
        log("INFO", "completed", "Spotify collection complete", saved_count=0)
        return
    spotify = Spotify(credentials_dir)
    market = fixture["collection"]["storefront"]
    for count, query in enumerate(targets, 1):
        params = {
            "q": query["text"], "type": "album,artist,track", "market": market,
            "limit": RESULTS_PER_TYPE, "offset": 0,
        }
        observation = {
            "surface": OBSERVATION_KEY,
            "storefront": market,
            "account_context": "client_credentials",
            "request": params,
        }
        try:
            sections = summarize(spotify.search(params))
        except HTTPError as error:
            if error.code != 400 or error.url.startswith(TOKEN_URL):
                raise
            observation.update(status="blocked", http_status=400, reason="Search rejected the query")
        else:
            observation.update(status="observed", http_status=200, sections=sections)
        observation["observed_at"] = utc_timestamp()
        query["observations"][OBSERVATION_KEY] = observation
        write_fixture(path, fixture)
        if count % 25 == 0:
            log("INFO", "checkpoint", "Saved Spotify search results", saved_count=count)
    log("INFO", "completed", "Spotify collection complete", saved_count=len(targets))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--credentials-dir", type=Path, default=DEFAULT_CREDENTIALS)
    parser.add_argument("--max-queries", type=int, help="Stop after processing this many pending queries")
    args = parser.parse_args()
    if args.max_queries is not None and args.max_queries < 1:
        parser.error("--max-queries must be positive")
    try:
        # Use a stable lock path so an atomic fixture replacement keeps the lock intact.
        fixture = args.fixture.resolve()
        fixture_key = sha256(str(fixture).encode()).hexdigest()[:16]
        lock_path = ROOT / ".local" / f"spotify-search-{fixture_key}.lock"
        lock_path.parent.mkdir(exist_ok=True)
        with lock_path.open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise CollectionError("A Spotify collector already holds the fixture lock") from error
            collect(fixture, args.credentials_dir, args.max_queries)
    except CollectionError as error:
        log("ERROR", "failed", str(error))
        return 1
    except HTTPError as error:
        log("ERROR", "failed", "Spotify rejected the request", http_status=error.code)
        return 1
    except (KeyError, TypeError, ValueError):
        log("ERROR", "failed", "Unexpected Spotify response or fixture format")
        return 1
    except OSError as error:
        log("ERROR", "failed", "Could not read or update the fixture", error_type=type(error).__name__)
        return 1
    except KeyboardInterrupt:
        log("INFO", "interrupted", "Spotify collection interrupted")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
