from __future__ import annotations

import argparse
import sys
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Allow the script to be run directly from the repo root via `task` or `python`.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.musicbrainz import MusicBrainzClient, format_artist_search_results


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the MusicBrainz artist search script."""
    parser = argparse.ArgumentParser(
        description="Search MusicBrainz for artists and print matching MBIDs."
    )
    parser.add_argument("query", help="Artist name substring to search for")
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of matching artists to print",
    )
    return parser.parse_args()


def main() -> int:
    """Run an artist search and print matching MBIDs for manual seed lookup."""
    args = parse_args()
    client = MusicBrainzClient()
    try:
        results = client.search_artists(args.query, limit=args.limit)
    except requests.RequestException as exc:
        raise SystemExit(f"MusicBrainz search failed: {exc}") from exc

    print(format_artist_search_results(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
