from __future__ import annotations

import argparse
from contextlib import closing
import json
import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from app import db
from app.config import get_settings
from app.logging_config import setup_logging
from app.worker import CrawlWorker
from app.repositories import ArtistRepository, CrawlQueueRepository
from app.types import DISCOVERY_JOB_TYPE

_logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the main crawler application entrypoint."""
    parser = argparse.ArgumentParser(
        description="Run the ListenBrainz graph worker against the configured queue."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Process at most one due crawl job and then exit",
    )
    return parser.parse_args()


def _coerce_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        normalized = value.strip()
    else:
        normalized = str(value).strip()
    return normalized or None


def seed_artist_jobs(
    connection: db.Connection,
    data_file: str = "data/artist_mbids.jsonl",
) -> None:
    """Seed the database with crawl jobs for a predefined list of artist MBIDs.

    Reads artist MBIDs from a JSONL file and creates discovery jobs for artists that
    don't already have pending or in-progress jobs in the queue.

    Args:
        connection: Database connection to use for seeding.
        data_file: Path to the JSONL file containing artist data. Each line should be
                   a JSON object with at minimum an "artist_mbid" field.
    """
    data_path = Path(data_file)
    if not data_path.exists():
        _logger.debug("seed_artist_jobs skipped missing_file path=%s", data_path)
        return

    artist_repo = ArtistRepository(connection)
    queue_repo = CrawlQueueRepository(connection)

    artist_mbids_to_seed = []
    artist_metadata_by_mbid: dict[UUID, dict[str, str | None]] = {}
    with open(data_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            data = json.loads(line)
            artist_mbid = UUID(data["artist_mbid"])
            artist_mbids_to_seed.append(artist_mbid)
            artist_name = _coerce_optional_text(
                data.get("matched_name")
                or data.get("artist_name")
                or data.get("name")
            )
            artist_type = _coerce_optional_text(
                data.get("artist_type") or data.get("type")
            )
            artist_country = _coerce_optional_text(data.get("country"))
            artist_disambiguation = _coerce_optional_text(data.get("disambiguation"))
            if any(
                [artist_name, artist_type, artist_country, artist_disambiguation]
            ):
                artist_metadata_by_mbid[artist_mbid] = {
                    "artist_name": artist_name,
                    "artist_type": artist_type,
                    "artist_country": artist_country,
                    "artist_disambiguation": artist_disambiguation,
                    "metadata_source": "musicbrainz",
                }

    # Check which artists already exist to avoid redundant inserts
    existing_artists = artist_repo.list_existing_artist_mbids(artist_mbids_to_seed)

    # Upsert all seeded artists so new metadata from JSONL can enrich existing rows.
    # The repository still preserves the shallowest discovery depth and max priority.
    for artist_mbid in artist_mbids_to_seed:
        metadata = artist_metadata_by_mbid.get(artist_mbid, {})
        artist_repo.upsert_artist(
            artist_mbid,
            discovery_depth=0,
            crawl_status="discovered",
            priority_score=1.0,
            artist_name=metadata.get("artist_name"),
            artist_type=metadata.get("artist_type"),
            artist_country=metadata.get("artist_country"),
            artist_disambiguation=metadata.get("artist_disambiguation"),
            metadata_source=metadata.get("metadata_source"),
        )

    queue_repo.enqueue_artists(
        [(mbid, None) for mbid in artist_mbids_to_seed],
        job_type=DISCOVERY_JOB_TYPE.EXPLORATION,
        priority=1.0,
    )

    _logger.info(
        "seed_artist_jobs completed path=%s mbids_in_file=%s already_known_artists=%s",
        data_path,
        len(artist_mbids_to_seed),
        len(existing_artists),
    )

    connection.commit()


def main() -> int:
    """Run the configured worker either once or as a long-lived loop."""
    args = parse_args()
    settings = get_settings()
    setup_logging(settings)

    with closing(db.connect_runtime(settings)) as connection:
        # TODO: We could potentially run multiple workers in parallel here, but for now we'll just run one.
        if settings.seed_artists_from_jsonl:
            seed_artist_jobs(connection)
        else:
            _logger.debug("main skipped jsonl seeding because it is disabled in settings")

        worker = CrawlWorker(connection, settings=settings)
        if args.once:
            worker.run_once()
            return 0

        worker.run_forever()
    return 0
