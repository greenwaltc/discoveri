from __future__ import annotations

import argparse
from contextlib import closing

from app import db
from app.config import get_settings
from app.worker import CrawlWorker

from app.repositories import CrawlQueueRepository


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

def seed_artist_jobs(connection: db.Connection) -> None:
    """Seed the database with crawl jobs for a predefined list of artist MBIDs."""

    crawl_repository = CrawlQueueRepository(connection)
    # crawl_repository.enqueue_artist(
    #     "",
    #     job_type: DISCOVERY_JOB_TYPE, priority: float, payload: dict[str, Any] | None = None, run_after: datetime | None = None) -> None
    # )

def main() -> int:
    """Run the configured worker either once or as a long-lived loop."""
    args = parse_args()
    settings = get_settings()

    with closing(db.connect_runtime(settings)) as connection:

        # TODO: We could potentially run multiple workers in parallel here, but for now we'll just run one.

        # TODO: For local smoke testing, populate the in-memory database with several crawl jobs (Artist MBIDs obtained from MusicBrainz) and then run the worker as normal.
        #    - This will allow us to test the full end-to-end flow of fetching similar artists from ListenBrainz and normalizing the response, without needing to set up a separate job producer or queue system.
        #    Artists and their MBIDs are found in the file `data/artist_mbids.jsonl`.

        worker = CrawlWorker(connection, settings=settings)
        if args.once:
            worker.run_once()
            return 0

        worker.run_forever()
    return 0
