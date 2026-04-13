from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging
import time
from typing import Any, Callable

import psycopg
import requests

from app import db
from app import metrics
from app.api import ListenBrainzAPIClient, ListenBrainzAPIError
from app.config import Settings, get_settings
from app.models import CrawlJobRecord
from app.reconcile import ReconciliationResult, reconcile_similar_artists_response
from app.repositories import ArtistRepository, CrawlQueueRepository, FetchRunRepository
from app.types import DISCOVERY_JOB_TYPE

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerIterationResult:
    """Outcome summary for one worker loop iteration."""

    status: str
    job_id: int | None = None
    artist_mbid: str | None = None
    fetch_run_id: int | None = None
    error_message: str | None = None
    reconciliation_result: ReconciliationResult | None = None


class CrawlWorker:
    """Single-process worker that claims crawl jobs, fetches artists, and reconciles results."""

    def __init__(
        self,
        connection: psycopg.Connection,
        *,
        settings: Settings | None = None,
        api_client: ListenBrainzAPIClient | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        """Create a worker bound to one persistent database connection."""
        self.connection = connection
        self.settings = settings or get_settings()
        self.api_client = api_client or ListenBrainzAPIClient(settings=self.settings)
        self.sleep_fn = sleep_fn
        self.artist_repository = ArtistRepository(connection)
        self.queue_repository = CrawlQueueRepository(connection)
        self.fetch_run_repository = FetchRunRepository(connection)

    def run_once(self) -> WorkerIterationResult:
        """Claim and process at most one due queue job."""
        job = self.queue_repository.claim_next_job(
            worker_id=self.settings.worker_id,
            claim_timeout_seconds=self.settings.queue_claim_timeout_seconds,
        )
        if job is None:
            metrics.record_idle_iteration()
            _logger.debug("worker_idle queue had no due job")
            return WorkerIterationResult(status="idle")
        _logger.info(
            "worker_claimed_job job_id=%s artist_mbid=%s job_type=%s",
            job.id,
            job.artist_mbid,
            job.job_type.value,
        )
        return self.process_job(job)

    def run_forever(self) -> None:
        """Run the worker loop continuously, sleeping only when the queue is idle."""
        while True:
            result = self.run_once()
            metrics.maybe_log_periodic_counter_snapshot(_logger)
            if result.status == "idle":
                self.sleep_fn(self.settings.poll_interval_seconds)

    def process_job(self, job: CrawlJobRecord) -> WorkerIterationResult:
        """Process one previously claimed queue job."""
        fetch_run_id = self._start_fetch_run(job.artist_mbid)

        try:
            response = self.api_client.fetch_similar_artists(job.artist_mbid)
            reconciliation_result = self._reconcile_claimed_job(
                job,
                response,
                fetch_run_id=fetch_run_id,
            )
        except Exception as exc:
            error_message = str(exc)
            with db.transaction(self.connection):
                self.fetch_run_repository.finish_run(
                    fetch_run_id,
                    status=_status_for_exception(exc),
                    error_message=error_message,
                    http_status=_extract_http_status(exc),
                )
                self.queue_repository.mark_job_failed(
                    job.id,
                    error_message=error_message,
                )
                self.artist_repository.mark_fetch_failed(job.artist_mbid)

            metrics.record_job_failed()
            _logger.warning(
                "worker_job_failed job_id=%s artist_mbid=%s fetch_run_id=%s error=%s",
                job.id,
                job.artist_mbid,
                fetch_run_id,
                error_message,
            )
            return WorkerIterationResult(
                status="failed",
                job_id=job.id,
                artist_mbid=str(job.artist_mbid),
                fetch_run_id=fetch_run_id,
                error_message=error_message,
            )

        metrics.record_job_completed()
        rr = reconciliation_result
        _logger.info(
            "worker_job_completed job_id=%s artist_mbid=%s fetch_run_id=%s "
            "neighbors=%s enqueued=%s new_edges=%s changed_edges=%s",
            job.id,
            job.artist_mbid,
            fetch_run_id,
            rr.neighbor_count,
            len(rr.enqueued_artist_mbids),
            len(rr.new_edge_mbids),
            len(rr.changed_edge_mbids),
        )
        return WorkerIterationResult(
            status="completed",
            job_id=job.id,
            artist_mbid=str(job.artist_mbid),
            fetch_run_id=fetch_run_id,
            reconciliation_result=reconciliation_result,
        )

    def _start_fetch_run(self, artist_mbid: Any) -> int:
        """Persist the start of a fetch before calling the external API."""
        with db.transaction(self.connection):
            return self.fetch_run_repository.start_run(artist_mbid)

    def _reconcile_claimed_job(
        self,
        job: CrawlJobRecord,
        response: Any,
        *,
        fetch_run_id: int,
    ) -> ReconciliationResult:
        """Reconcile one fetched API response and finalize the queue state transactionally."""
        with db.transaction(self.connection):
            reconciliation_result = reconcile_similar_artists_response(
                self.connection,
                response,
                source_discovery_depth=self._resolve_source_discovery_depth(job),
                fetch_run_id=fetch_run_id,
                manage_transaction=False,
            )
            self.queue_repository.mark_job_completed(job.id)
            self._schedule_refresh_job(job)
        return reconciliation_result

    def _resolve_source_discovery_depth(self, job: CrawlJobRecord) -> int | None:
        """Derive the source artist discovery depth from the claimed job payload."""
        payload_depth = job.payload.get("discovery_depth")
        if payload_depth is not None:
            return int(payload_depth)
        if job.job_type == DISCOVERY_JOB_TYPE.EXPLORATION:
            return 0
        return None

    def _schedule_refresh_job(self, job: CrawlJobRecord) -> None:
        """Schedule a future refresh for the source artist after a successful fetch."""
        self.queue_repository.enqueue_artist(
            job.artist_mbid,
            job_type=DISCOVERY_JOB_TYPE.REFRESH,
            priority=self.settings.refresh_job_priority,
            run_after=datetime.now(UTC)
            + timedelta(seconds=self.settings.refresh_interval_seconds),
            payload={
                "scheduled_by": self.settings.worker_id,
                "source_job_id": job.id,
            },
        )


def _status_for_exception(exc: Exception) -> str:
    """Map processing exceptions into the stored fetch-run status vocabulary."""
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, ListenBrainzAPIError) and isinstance(exc.__cause__, requests.Timeout):
        return "timeout"
    return "failed"


def _extract_http_status(exc: Exception) -> int | None:
    """Extract an HTTP status code from request-layer exceptions when available."""
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return int(exc.response.status_code)
    if isinstance(exc, ListenBrainzAPIError):
        cause = exc.__cause__
        if isinstance(cause, requests.HTTPError) and cause.response is not None:
            return int(cause.response.status_code)
    return None
