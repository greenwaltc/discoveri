from __future__ import annotations

import argparse
from contextlib import closing
import json
import logging
from pathlib import Path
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
    with open(data_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            data = json.loads(line)
            artist_mbid = UUID(data["artist_mbid"])
            artist_mbids_to_seed.append(artist_mbid)

    # Check which artists already exist to avoid redundant inserts
    existing_artists = artist_repo.list_existing_artist_mbids(artist_mbids_to_seed)

    # Add only new artists and enqueue discovery jobs in one batch (one lock / limit check).
    # The repository handles duplicate open jobs internally.
    for artist_mbid in artist_mbids_to_seed:
        if artist_mbid not in existing_artists:
            artist_repo.upsert_artist(
                artist_mbid,
                discovery_depth=0,
                crawl_status="discovered",
                priority_score=1.0,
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
