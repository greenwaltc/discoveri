from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import UUID

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Allow the script to be run directly from the repo root via `task` or `python`.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.api import ListenBrainzAPIClient
from app.api import ListenBrainzAPIError
from app.config import get_settings
from app.fetch_once import (
    DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
    fetch_once_json,
    fetch_once_with_in_memory_persistence_json,
)
from app.logging_config import setup_logging


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the one-shot similar-artists fetch script."""
    parser = argparse.ArgumentParser(
        description="Fetch similar artists for a single MusicBrainz artist MBID."
    )
    parser.add_argument("artist_mbid", help="Artist MusicBrainz ID")
    parser.add_argument(
        "--persist-in-memory",
        action="store_true",
        help="Persist fetched artists and edges to the in-memory test DB and print a verification summary",
    )
    parser.add_argument(
        "--max-neighbors",
        type=int,
        default=DEFAULT_FETCH_ONCE_NEIGHBOR_LIMIT,
        help="Maximum number of similar artists to print and persist",
    )
    return parser.parse_args()


def main() -> int:
    """Run a one-shot fetch and print normalized neighbors as JSON."""
    args = parse_args()
    setup_logging(get_settings())
    client = ListenBrainzAPIClient()
    try:
        if args.persist_in_memory:
            print(
                fetch_once_with_in_memory_persistence_json(
                    client,
                    UUID(args.artist_mbid),
                    max_neighbors=args.max_neighbors,
                )
            )
        else:
            print(
                fetch_once_json(
                    client,
                    UUID(args.artist_mbid),
                    max_neighbors=args.max_neighbors,
                )
            )
    except requests.RequestException as exc:
        raise SystemExit(f"ListenBrainz fetch failed: {exc}") from exc
    except ListenBrainzAPIError as exc:
        if exc.__cause__ is not None:
            raise SystemExit(f"{exc} ({exc.__cause__})") from exc
        raise SystemExit(str(exc)) from exc
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
