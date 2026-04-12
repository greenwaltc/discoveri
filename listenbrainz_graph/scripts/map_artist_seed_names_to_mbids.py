from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Allow the script to be run directly from the repo root via `task` or `python`.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.musicbrainz import (
    MusicBrainzClient,
    choose_best_artist_match,
    serialize_artist_mbid_mapping,
)


DEFAULT_INPUT_PATH = PROJECT_ROOT / "data" / "artist_seed_list_name_only.json"
DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "data" / "artist_mbids.jsonl"
DEFAULT_REQUEST_MIN_INTERVAL_SECONDS = 1.1


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the seed-artist MBID mapping script."""
    parser = argparse.ArgumentParser(
        description="Map a JSON list of artist names to MusicBrainz artist MBIDs."
    )
    parser.add_argument(
        "--input",
        default=str(DEFAULT_INPUT_PATH),
        help="Path to the input JSON file containing a list of artist names",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT_PATH),
        help="Path to the output JSONL file that will receive artist MBID mappings",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of MusicBrainz search results to inspect per artist",
    )
    parser.add_argument(
        "--request-min-interval-seconds",
        type=float,
        default=DEFAULT_REQUEST_MIN_INTERVAL_SECONDS,
        help="Minimum delay between MusicBrainz requests",
    )
    return parser.parse_args()


def load_artist_seed_names(path: str | Path) -> list[str]:
    """Load and validate a JSON array of artist name strings."""
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    if not isinstance(payload, list):
        raise ValueError("Seed input must be a JSON list")
    if not all(isinstance(item, str) for item in payload):
        raise ValueError("Seed input must contain only artist name strings")
    return payload


def load_existing_artist_mbid_mappings(
    path: str | Path,
) -> dict[str, dict[str, object]]:
    """Load existing JSONL artist mappings keyed by exact `artist_name`."""
    output_path = Path(path)
    if not output_path.exists():
        return {}

    mappings: dict[str, dict[str, object]] = {}
    with open(output_path, "r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue

            payload = json.loads(stripped)
            if not isinstance(payload, dict):
                raise ValueError(
                    f"Existing mapping line {line_number} must be a JSON object"
                )

            artist_name = payload.get("artist_name")
            if not isinstance(artist_name, str) or not artist_name:
                raise ValueError(
                    f"Existing mapping line {line_number} is missing artist_name"
                )

            mappings[artist_name] = payload

    return mappings


def map_artist_seed_name(
    client: MusicBrainzClient,
    artist_name: str,
    *,
    limit: int,
) -> dict[str, object]:
    """Resolve one seed artist name into a best-effort MusicBrainz MBID mapping."""
    results = client.search_artists(artist_name, limit=limit)
    best_match = choose_best_artist_match(artist_name, results)
    return serialize_artist_mbid_mapping(artist_name, best_match)


def append_artist_mbid_mapping(
    path: str | Path,
    mapping: dict[str, object],
) -> None:
    """Append one seed artist MBID mapping row to a JSONL output file."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "a", encoding="utf-8") as handle:
        json.dump(mapping, handle, ensure_ascii=False)
        handle.write("\n")


def map_artist_seed_names_incrementally(
    client: MusicBrainzClient,
    artist_names: list[str],
    *,
    output_path: str | Path,
    limit: int,
) -> dict[str, int]:
    """Append missing artist mappings to JSONL while skipping exact-name matches."""
    existing_mappings = load_existing_artist_mbid_mappings(output_path)
    summary = {
        "total": len(artist_names),
        "skipped": 0,
        "written": 0,
    }

    # TODO: skip if artist_mbid is not returned from MusicBrainz search results, to avoid repeated failed lookups for unmapped artists
    for artist_name in artist_names:
        if artist_name in existing_mappings:
            summary["skipped"] += 1
            continue

        mapping = map_artist_seed_name(client, artist_name, limit=limit)
        append_artist_mbid_mapping(output_path, mapping)
        existing_mappings[artist_name] = mapping
        summary["written"] += 1

    return summary


def main() -> int:
    """Resolve a seed artist list into MBIDs and append the JSONL output file."""
    args = parse_args()
    client = MusicBrainzClient(
        request_min_interval_seconds=args.request_min_interval_seconds
    )

    try:
        artist_names = load_artist_seed_names(args.input)
        summary = map_artist_seed_names_incrementally(
            client,
            artist_names,
            output_path=args.output,
            limit=args.limit,
        )
    except requests.RequestException as exc:
        raise SystemExit(f"MusicBrainz mapping failed: {exc}") from exc
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc

    print(
        f"Processed {summary['total']} artist seeds: "
        f"wrote {summary['written']}, skipped {summary['skipped']} existing rows in "
        f"{args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
