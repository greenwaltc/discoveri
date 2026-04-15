from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
import json
from typing import Any
from uuid import UUID

import psycopg

from app import db
from app.models import CrawlJobRecord
from app.types import DISCOVERY_JOB_TYPE


def _as_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


class ArtistRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        """Create an artist repository bound to one database connection."""
        self.connection = connection

    def upsert_artist(
        self,
        artist_mbid: UUID,
        *,
        discovery_depth: int | None = None,
        crawl_status: str = "discovered",
        priority_score: float = 0.0,
        artist_name: str | None = None,
        artist_type: str | None = None,
        artist_country: str | None = None,
        artist_disambiguation: str | None = None,
        metadata_source: str | None = None,
    ) -> None:
        """Insert or refresh a discovered artist row without lowering priority."""
        normalized_artist_name = _as_optional_text(artist_name)
        normalized_artist_type = _as_optional_text(artist_type)
        normalized_artist_country = _as_optional_text(artist_country)
        normalized_artist_disambiguation = _as_optional_text(artist_disambiguation)
        normalized_metadata_source = _as_optional_text(metadata_source)
        has_metadata_update = any(
            [
                normalized_artist_name,
                normalized_artist_type,
                normalized_artist_country,
                normalized_artist_disambiguation,
            ]
        )
        metadata_updated_at = datetime.now(UTC) if has_metadata_update else None
        sqlite_metadata_updated_at = (
            metadata_updated_at.isoformat() if metadata_updated_at is not None else None
        )

        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    INSERT INTO artists (
                        artist_mbid,
                        discovery_depth,
                        crawl_status,
                        priority_score,
                        artist_name,
                        artist_type,
                        artist_country,
                        artist_disambiguation,
                        metadata_source,
                        metadata_updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (artist_mbid)
                    DO UPDATE SET
                        discovery_depth = CASE
                            WHEN artists.discovery_depth IS NULL THEN excluded.discovery_depth
                            WHEN excluded.discovery_depth IS NULL THEN artists.discovery_depth
                            ELSE MIN(artists.discovery_depth, excluded.discovery_depth)
                        END,
                        priority_score = MAX(
                            artists.priority_score,
                            excluded.priority_score
                        ),
                        artist_name = COALESCE(
                            excluded.artist_name,
                            artists.artist_name
                        ),
                        artist_type = COALESCE(
                            excluded.artist_type,
                            artists.artist_type
                        ),
                        artist_country = COALESCE(
                            excluded.artist_country,
                            artists.artist_country
                        ),
                        artist_disambiguation = COALESCE(
                            excluded.artist_disambiguation,
                            artists.artist_disambiguation
                        ),
                        metadata_source = CASE
                            WHEN excluded.artist_name IS NOT NULL
                              OR excluded.artist_type IS NOT NULL
                              OR excluded.artist_country IS NOT NULL
                              OR excluded.artist_disambiguation IS NOT NULL
                            THEN COALESCE(excluded.metadata_source, artists.metadata_source)
                            ELSE artists.metadata_source
                        END,
                        metadata_updated_at = CASE
                            WHEN excluded.artist_name IS NOT NULL
                              OR excluded.artist_type IS NOT NULL
                              OR excluded.artist_country IS NOT NULL
                              OR excluded.artist_disambiguation IS NOT NULL
                            THEN excluded.metadata_updated_at
                            ELSE artists.metadata_updated_at
                        END,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        str(artist_mbid),
                        discovery_depth,
                        crawl_status,
                        priority_score,
                        normalized_artist_name,
                        normalized_artist_type,
                        normalized_artist_country,
                        normalized_artist_disambiguation,
                        normalized_metadata_source,
                        sqlite_metadata_updated_at,
                    ),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO artists (
                        artist_mbid,
                        discovery_depth,
                        crawl_status,
                        priority_score,
                        artist_name,
                        artist_type,
                        artist_country,
                        artist_disambiguation,
                        metadata_source,
                        metadata_updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (artist_mbid)
                    DO UPDATE SET
                        discovery_depth = CASE
                            WHEN artists.discovery_depth IS NULL THEN EXCLUDED.discovery_depth
                            WHEN EXCLUDED.discovery_depth IS NULL THEN artists.discovery_depth
                            ELSE LEAST(artists.discovery_depth, EXCLUDED.discovery_depth)
                        END,
                        priority_score = GREATEST(
                            artists.priority_score,
                            EXCLUDED.priority_score
                        ),
                        artist_name = COALESCE(
                            EXCLUDED.artist_name,
                            artists.artist_name
                        ),
                        artist_type = COALESCE(
                            EXCLUDED.artist_type,
                            artists.artist_type
                        ),
                        artist_country = COALESCE(
                            EXCLUDED.artist_country,
                            artists.artist_country
                        ),
                        artist_disambiguation = COALESCE(
                            EXCLUDED.artist_disambiguation,
                            artists.artist_disambiguation
                        ),
                        metadata_source = CASE
                            WHEN EXCLUDED.artist_name IS NOT NULL
                              OR EXCLUDED.artist_type IS NOT NULL
                              OR EXCLUDED.artist_country IS NOT NULL
                              OR EXCLUDED.artist_disambiguation IS NOT NULL
                            THEN COALESCE(EXCLUDED.metadata_source, artists.metadata_source)
                            ELSE artists.metadata_source
                        END,
                        metadata_updated_at = CASE
                            WHEN EXCLUDED.artist_name IS NOT NULL
                              OR EXCLUDED.artist_type IS NOT NULL
                              OR EXCLUDED.artist_country IS NOT NULL
                              OR EXCLUDED.artist_disambiguation IS NOT NULL
                            THEN EXCLUDED.metadata_updated_at
                            ELSE artists.metadata_updated_at
                        END,
                        updated_at = NOW()
                    """,
                    (
                        artist_mbid,
                        discovery_depth,
                        crawl_status,
                        priority_score,
                        normalized_artist_name,
                        normalized_artist_type,
                        normalized_artist_country,
                        normalized_artist_disambiguation,
                        normalized_metadata_source,
                        metadata_updated_at,
                    ),
                )

    def upsert_artists(
        self,
        artist_mbids: Sequence[UUID],
        *,
        discovery_depth: int | None = None,
        crawl_status: str = "discovered",
        priority_score: float = 0.0,
        artist_metadata_by_mbid: Mapping[UUID, dict[str, str | None]] | None = None,
    ) -> None:
        """Insert or refresh a batch of artist rows."""
        for artist_mbid in artist_mbids:
            artist_metadata = (
                artist_metadata_by_mbid.get(artist_mbid, {})
                if artist_metadata_by_mbid is not None
                else {}
            )
            self.upsert_artist(
                artist_mbid,
                discovery_depth=discovery_depth,
                crawl_status=crawl_status,
                priority_score=priority_score,
                artist_name=artist_metadata.get("artist_name"),
                artist_type=artist_metadata.get("artist_type"),
                artist_country=artist_metadata.get("artist_country"),
                artist_disambiguation=artist_metadata.get("artist_disambiguation"),
                metadata_source=artist_metadata.get("metadata_source"),
            )

    def list_existing_artist_mbids(self, artist_mbids: Sequence[UUID]) -> set[UUID]:
        """Return the subset of artist MBIDs that already exist in the local store."""
        normalized_mbids = [str(artist_mbid) for artist_mbid in artist_mbids]
        if not normalized_mbids:
            return set()

        placeholders = ", ".join(
            "?" if db.is_sqlite_connection(self.connection) else "%s"
            for _ in normalized_mbids
        )

        with db.open_cursor(self.connection) as cursor:
            cursor.execute(
                f"SELECT artist_mbid FROM artists WHERE artist_mbid IN ({placeholders})",
                tuple(normalized_mbids),
            )
            rows = cursor.fetchall()

        return {UUID(str(row["artist_mbid"])) for row in rows}

    def get_artist(self, artist_mbid: UUID) -> dict[str, Any] | None:
        """Fetch a single artist row by MBID."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    "SELECT * FROM artists WHERE artist_mbid = ?",
                    (str(artist_mbid),),
                )
            else:
                cursor.execute(
                    "SELECT * FROM artists WHERE artist_mbid = %s",
                    (artist_mbid,),
                )
            row = cursor.fetchone()
        return dict(row) if row is not None else None

    def mark_fetch_succeeded(
        self,
        artist_mbid: UUID,
        *,
        changed: bool,
    ) -> None:
        """Record a successful fetch and optionally bump change counters."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    UPDATE artists
                    SET
                        last_fetched_at = CURRENT_TIMESTAMP,
                        times_fetched = times_fetched + 1,
                        times_changed = times_changed + CASE WHEN ? THEN 1 ELSE 0 END,
                        last_change_at = CASE
                            WHEN ? THEN CURRENT_TIMESTAMP
                            ELSE last_change_at
                        END,
                        crawl_status = 'fetched',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE artist_mbid = ?
                    """,
                    (changed, changed, str(artist_mbid)),
                )
            else:
                cursor.execute(
                    """
                    UPDATE artists
                    SET
                        last_fetched_at = NOW(),
                        times_fetched = times_fetched + 1,
                        times_changed = times_changed + CASE WHEN %s THEN 1 ELSE 0 END,
                        last_change_at = CASE
                            WHEN %s THEN NOW()
                            ELSE last_change_at
                        END,
                        crawl_status = 'fetched',
                        updated_at = NOW()
                    WHERE artist_mbid = %s
                    """,
                    (changed, changed, artist_mbid),
                )

    def mark_fetch_failed(self, artist_mbid: UUID) -> None:
        """Record a failed fetch attempt for one artist."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    UPDATE artists
                    SET
                        crawl_status = 'error',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE artist_mbid = ?
                    """,
                    (str(artist_mbid),),
                )
            else:
                cursor.execute(
                    """
                    UPDATE artists
                    SET
                        crawl_status = 'error',
                        updated_at = NOW()
                    WHERE artist_mbid = %s
                    """,
                    (artist_mbid,),
                )


class SimilarityEdgeRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        """Create a similarity-edge repository bound to one database connection."""
        self.connection = connection

    def upsert_edges(
        self,
        source_artist_mbid: UUID,
        neighbors: Sequence[dict[str, Any]],
    ) -> None:
        """Insert or refresh all known edges for one source artist."""
        with db.open_cursor(self.connection) as cursor:
            for rank, neighbor in enumerate(neighbors, start=1):
                if db.is_sqlite_connection(self.connection):
                    cursor.execute(
                        """
                        INSERT INTO artist_similarity_edges (
                            source_artist_mbid,
                            target_artist_mbid,
                            similarity_score,
                            similarity_rank,
                            first_seen_at,
                            last_seen_at,
                            last_confirmed_at,
                            consecutive_misses,
                            is_active
                        )
                        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0, 1)
                        ON CONFLICT (source_artist_mbid, target_artist_mbid)
                        DO UPDATE SET
                            similarity_score = excluded.similarity_score,
                            similarity_rank = excluded.similarity_rank,
                            last_seen_at = CURRENT_TIMESTAMP,
                            last_confirmed_at = CURRENT_TIMESTAMP,
                            consecutive_misses = 0,
                            is_active = 1,
                            updated_at = CURRENT_TIMESTAMP
                        """,
                        (
                            str(source_artist_mbid),
                            str(neighbor["artist_mbid"]),
                            neighbor.get("score"),
                            neighbor.get("rank", rank),
                        ),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO artist_similarity_edges (
                            source_artist_mbid,
                            target_artist_mbid,
                            similarity_score,
                            similarity_rank,
                            first_seen_at,
                            last_seen_at,
                            last_confirmed_at,
                            consecutive_misses,
                            is_active
                        )
                        VALUES (%s, %s, %s, %s, NOW(), NOW(), NOW(), 0, TRUE)
                        ON CONFLICT (source_artist_mbid, target_artist_mbid)
                        DO UPDATE SET
                            similarity_score = EXCLUDED.similarity_score,
                            similarity_rank = EXCLUDED.similarity_rank,
                            last_seen_at = NOW(),
                            last_confirmed_at = NOW(),
                            consecutive_misses = 0,
                            is_active = TRUE,
                            updated_at = NOW()
                        """,
                        (
                            source_artist_mbid,
                            neighbor["artist_mbid"],
                            neighbor.get("score"),
                            neighbor.get("rank", rank),
                        ),
                    )

    def list_edges_for_source(self, source_artist_mbid: UUID) -> list[dict[str, Any]]:
        """Return all stored similarity edges for one source artist."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    SELECT * FROM artist_similarity_edges
                    WHERE source_artist_mbid = ?
                    ORDER BY similarity_rank ASC, target_artist_mbid ASC
                    """,
                    (str(source_artist_mbid),),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM artist_similarity_edges
                    WHERE source_artist_mbid = %s
                    ORDER BY similarity_rank ASC, target_artist_mbid ASC
                    """,
                    (source_artist_mbid,),
                )
            rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def list_active_edges_for_source(self, source_artist_mbid: UUID) -> list[dict[str, Any]]:
        """Return only active similarity edges for one source artist."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    SELECT * FROM artist_similarity_edges
                    WHERE source_artist_mbid = ?
                      AND is_active = 1
                    ORDER BY similarity_rank ASC, target_artist_mbid ASC
                    """,
                    (str(source_artist_mbid),),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM artist_similarity_edges
                    WHERE source_artist_mbid = %s
                      AND is_active = TRUE
                    ORDER BY similarity_rank ASC, target_artist_mbid ASC
                    """,
                    (source_artist_mbid,),
                )
            rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def mark_edges_missing(
        self,
        source_artist_mbid: UUID,
        target_artist_mbids: Sequence[UUID],
        *,
        retire_after_misses: int,
    ) -> None:
        """Increment miss counters for absent edges and retire them once stale enough."""
        if not target_artist_mbids:
            return

        for target_artist_mbid in target_artist_mbids:
            with db.open_cursor(self.connection) as cursor:
                if db.is_sqlite_connection(self.connection):
                    cursor.execute(
                        """
                        UPDATE artist_similarity_edges
                        SET
                            consecutive_misses = consecutive_misses + 1,
                            is_active = CASE
                                WHEN consecutive_misses + 1 >= ? THEN 0
                                ELSE is_active
                            END,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE source_artist_mbid = ?
                          AND target_artist_mbid = ?
                          AND is_active = 1
                        """,
                        (
                            retire_after_misses,
                            str(source_artist_mbid),
                            str(target_artist_mbid),
                        ),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE artist_similarity_edges
                        SET
                            consecutive_misses = consecutive_misses + 1,
                            is_active = CASE
                                WHEN consecutive_misses + 1 >= %s THEN FALSE
                                ELSE is_active
                            END,
                            updated_at = NOW()
                        WHERE source_artist_mbid = %s
                          AND target_artist_mbid = %s
                          AND is_active = TRUE
                        """,
                        (
                            retire_after_misses,
                            source_artist_mbid,
                            target_artist_mbid,
                        ),
                    )


class CrawlQueueRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        """Create a crawl-queue repository bound to one database connection."""
        self.connection = connection

    @staticmethod
    def _pending_count_capped(
        cursor: Any,
        *,
        is_sqlite: bool,
        limit: int,
    ) -> int:
        """Return min(actual pending count, limit) using a bounded scan."""
        if is_sqlite:
            cursor.execute(
                """
                SELECT COUNT(*) AS pending_cap
                FROM (
                    SELECT 1 FROM crawl_queue WHERE status = 'pending' LIMIT ?
                ) t
                """,
                (limit,),
            )
        else:
            cursor.execute(
                """
                SELECT COUNT(*) AS pending_cap
                FROM (
                    SELECT 1 FROM crawl_queue WHERE status = 'pending' LIMIT %s
                ) sub
                """,
                (limit,),
            )
        row = cursor.fetchone()
        assert row is not None
        return int(row["pending_cap"])

    def enqueue_artists(
        self,
        items: Sequence[tuple[UUID, dict[str, Any] | None]],
        *,
        job_type: DISCOVERY_JOB_TYPE,
        priority: float,
        run_after: datetime | None = None,
    ) -> tuple[UUID, ...]:
        """Insert or refresh crawl jobs for many artists under one lock and limit check.

        Pending-queue capacity matches calling :meth:`enqueue_artist` once per item
        in order: when the pending cap is reached, remaining artists are skipped
        (no insert or merge), including for artists that only had an open-job update.

        Returns artist MBIDs for which a queue row was written (insert or merge).
        """
        if not items:
            return ()

        from app.config import get_settings

        settings = get_settings()
        scheduled_run_after = run_after or datetime.now(UTC)
        limit = settings.crawl_queue_pending_limit
        is_sqlite = db.is_sqlite_connection(self.connection)
        enqueued: list[UUID] = []

        with db.open_cursor(self.connection) as cursor:
            if not is_sqlite:
                cursor.execute("SELECT pg_advisory_lock(12345)")

            try:
                capped = self._pending_count_capped(cursor, is_sqlite=is_sqlite, limit=limit)
                pending_running = capped

                if capped < limit:
                    for artist_mbid, payload in items:
                        payload_dict = dict(payload or {})
                        payload_json = json.dumps(payload_dict, sort_keys=True)

                        if pending_running >= limit:
                            break

                        if is_sqlite:
                            sqlite_run_after = _format_sqlite_timestamp(scheduled_run_after)
                            cursor.execute(
                                """
                                SELECT id, priority, payload
                                FROM crawl_queue
                                WHERE artist_mbid = ?
                                  AND job_type = ?
                                  AND status IN ('pending', 'claimed')
                                ORDER BY id ASC
                                LIMIT 1
                                """,
                                (str(artist_mbid), job_type.value),
                            )
                            row = cursor.fetchone()
                            if row is not None:
                                merged_payload = json.loads(row["payload"] or "{}")
                                merged_payload.update(payload_dict)
                                cursor.execute(
                                    """
                                    UPDATE crawl_queue
                                    SET
                                        priority = MAX(priority, ?),
                                        payload = ?,
                                        run_after = CASE
                                            WHEN run_after <= ? THEN run_after
                                            ELSE ?
                                        END,
                                        updated_at = CURRENT_TIMESTAMP
                                    WHERE id = ?
                                    """,
                                    (
                                        priority,
                                        json.dumps(merged_payload, sort_keys=True),
                                        sqlite_run_after,
                                        sqlite_run_after,
                                        row["id"],
                                    ),
                                )
                            else:
                                cursor.execute(
                                    """
                                    INSERT INTO crawl_queue (
                                        artist_mbid,
                                        job_type,
                                        priority,
                                        run_after,
                                        payload
                                    )
                                    VALUES (?, ?, ?, ?, ?)
                                    """,
                                    (
                                        str(artist_mbid),
                                        job_type.value,
                                        priority,
                                        sqlite_run_after,
                                        payload_json,
                                    ),
                                )
                                pending_running += 1

                            cursor.execute(
                                """
                                UPDATE artists
                                SET
                                    crawl_status = 'queued',
                                    priority_score = MAX(priority_score, ?),
                                    updated_at = CURRENT_TIMESTAMP
                                WHERE artist_mbid = ?
                                """,
                                (priority, str(artist_mbid)),
                            )
                        else:
                            cursor.execute(
                                """
                                SELECT id, priority, payload
                                FROM crawl_queue
                                WHERE artist_mbid = %s
                                  AND job_type = %s
                                  AND status IN ('pending', 'claimed')
                                ORDER BY id ASC
                                LIMIT 1
                                """,
                                (artist_mbid, job_type.value),
                            )
                            row = cursor.fetchone()
                            if row is not None:
                                cursor.execute(
                                    """
                                    UPDATE crawl_queue
                                    SET
                                        priority = GREATEST(priority, %s),
                                        run_after = LEAST(run_after, %s),
                                        payload = COALESCE(crawl_queue.payload, '{}'::jsonb)
                                            || %s::jsonb,
                                        updated_at = NOW()
                                    WHERE id = %s
                                    """,
                                    (
                                        priority,
                                        scheduled_run_after,
                                        payload_json,
                                        row["id"],
                                    ),
                                )
                            else:
                                cursor.execute(
                                    """
                                    INSERT INTO crawl_queue (
                                        artist_mbid,
                                        job_type,
                                        priority,
                                        run_after,
                                        payload
                                    )
                                    VALUES (%s, %s, %s, %s, %s::jsonb)
                                    """,
                                    (
                                        artist_mbid,
                                        job_type.value,
                                        priority,
                                        scheduled_run_after,
                                        payload_json,
                                    ),
                                )
                                pending_running += 1

                            cursor.execute(
                                """
                                UPDATE artists
                                SET
                                    crawl_status = 'queued',
                                    priority_score = GREATEST(priority_score, %s),
                                    updated_at = NOW()
                                WHERE artist_mbid = %s
                                """,
                                (priority, artist_mbid),
                            )

                        enqueued.append(artist_mbid)
            finally:
                if not is_sqlite:
                    cursor.execute("SELECT pg_advisory_unlock(12345)")

        return tuple(enqueued)

    def enqueue_artist(
        self,
        artist_mbid: UUID,
        *,
        job_type: DISCOVERY_JOB_TYPE,
        priority: float,
        payload: dict[str, Any] | None = None,
        run_after: datetime | None = None,
    ) -> tuple[UUID, ...]:
        """Insert or refresh a crawl job for one artist."""
        return self.enqueue_artists(
            [(artist_mbid, payload)],
            job_type=job_type,
            priority=priority,
            run_after=run_after,
        )

    def list_jobs_for_artist(self, artist_mbid: UUID) -> list[dict[str, Any]]:
        """Return all queued jobs for one artist."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    SELECT * FROM crawl_queue
                    WHERE artist_mbid = ?
                    ORDER BY id ASC
                    """,
                    (str(artist_mbid),),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM crawl_queue
                    WHERE artist_mbid = %s
                    ORDER BY id ASC
                    """,
                    (artist_mbid,),
                )
            rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def claim_next_job(
        self,
        *,
        worker_id: str,
        claim_timeout_seconds: float,
    ) -> CrawlJobRecord | None:
        """Atomically claim the next due crawl job for one worker."""
        if db.is_sqlite_connection(self.connection):
            return self._claim_next_job_sqlite(
                worker_id=worker_id,
                claim_timeout_seconds=claim_timeout_seconds,
            )
        return self._claim_next_job_postgres(
            worker_id=worker_id,
            claim_timeout_seconds=claim_timeout_seconds,
        )

    def mark_job_completed(self, job_id: int) -> None:
        """Transition a claimed job into the completed state."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    UPDATE crawl_queue
                    SET
                        status = 'completed',
                        finished_at = CURRENT_TIMESTAMP,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (job_id,),
                )
            else:
                cursor.execute(
                    """
                    UPDATE crawl_queue
                    SET
                        status = 'completed',
                        finished_at = NOW(),
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (job_id,),
                )

    def mark_job_failed(
        self,
        job_id: int,
        *,
        error_message: str,
    ) -> None:
        """Transition a claimed job into the failed state with an error message."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    UPDATE crawl_queue
                    SET
                        status = 'failed',
                        finished_at = CURRENT_TIMESTAMP,
                        last_error = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (error_message, job_id),
                )
            else:
                cursor.execute(
                    """
                    UPDATE crawl_queue
                    SET
                        status = 'failed',
                        finished_at = NOW(),
                        last_error = %s,
                        updated_at = NOW()
                    WHERE id = %s
                    """,
                    (error_message, job_id),
                )

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        """Fetch one crawl-queue row by identifier."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute("SELECT * FROM crawl_queue WHERE id = ?", (job_id,))
            else:
                cursor.execute("SELECT * FROM crawl_queue WHERE id = %s", (job_id,))
            row = cursor.fetchone()
        return dict(row) if row is not None else None

    def _claim_next_job_sqlite(
        self,
        *,
        worker_id: str,
        claim_timeout_seconds: float,
    ) -> CrawlJobRecord | None:
        """Claim the next job using SQLite-compatible locking semantics."""
        stale_before = _format_sqlite_timestamp(
            datetime.now(UTC) - timedelta(seconds=claim_timeout_seconds)
        )

        with db.transaction(self.connection):
            with db.open_cursor(self.connection) as cursor:
                cursor.execute(
                    """
                    SELECT *
                    FROM crawl_queue
                    WHERE (
                        status = 'pending'
                        AND run_after <= CURRENT_TIMESTAMP
                    ) OR (
                        status = 'claimed'
                        AND claimed_at IS NOT NULL
                        AND claimed_at <= ?
                    )
                    ORDER BY priority DESC, run_after ASC, id ASC
                    LIMIT 1
                    """,
                    (stale_before,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None

                cursor.execute(
                    """
                    UPDATE crawl_queue
                    SET
                        status = 'claimed',
                        claimed_at = CURRENT_TIMESTAMP,
                        finished_at = NULL,
                        worker_id = ?,
                        attempts = attempts + 1,
                        last_error = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (worker_id, row["id"]),
                )
                cursor.execute("SELECT * FROM crawl_queue WHERE id = ?", (row["id"],))
                claimed_row = cursor.fetchone()

        return _deserialize_crawl_job(claimed_row) if claimed_row is not None else None

    def _claim_next_job_postgres(
        self,
        *,
        worker_id: str,
        claim_timeout_seconds: float,
    ) -> CrawlJobRecord | None:
        """Claim the next job using PostgreSQL row locking with SKIP LOCKED."""
        with db.transaction(self.connection):
            with db.open_cursor(self.connection) as cursor:
                cursor.execute(
                    """
                    WITH next_job AS (
                        SELECT id
                        FROM crawl_queue
                        WHERE (
                            status = 'pending'
                            AND run_after <= NOW()
                        ) OR (
                            status = 'claimed'
                            AND claimed_at IS NOT NULL
                            AND claimed_at <= NOW() - (%s * INTERVAL '1 second')
                        )
                        ORDER BY priority DESC, run_after ASC, id ASC
                        FOR UPDATE SKIP LOCKED
                        LIMIT 1
                    )
                    UPDATE crawl_queue
                    SET
                        status = 'claimed',
                        claimed_at = NOW(),
                        finished_at = NULL,
                        worker_id = %s,
                        attempts = attempts + 1,
                        last_error = NULL,
                        updated_at = NOW()
                    FROM next_job
                    WHERE crawl_queue.id = next_job.id
                    RETURNING crawl_queue.*
                    """,
                    (claim_timeout_seconds, worker_id),
                )
                row = cursor.fetchone()

        return _deserialize_crawl_job(row) if row is not None else None


class FetchRunRepository:
    def __init__(self, connection: psycopg.Connection) -> None:
        """Create a fetch-run repository bound to one database connection."""
        self.connection = connection

    def start_run(self, artist_mbid: UUID) -> int:
        """Create a fetch-run record and return its identifier."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    INSERT INTO artist_fetch_runs (
                        artist_mbid,
                        status
                    )
                    VALUES (?, 'started')
                    """,
                    (str(artist_mbid),),
                )
                return int(cursor.lastrowid)

            cursor.execute(
                """
                INSERT INTO artist_fetch_runs (
                    artist_mbid,
                    status
                )
                VALUES (%s, 'started')
                RETURNING id
                """,
                (artist_mbid,),
            )
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("Failed to create fetch run")
            return int(row["id"])

    def finish_run(
        self,
        run_id: int,
        *,
        status: str,
        neighbor_count: int | None = None,
        error_message: str | None = None,
        http_status: int | None = None,
        response_fingerprint: str | None = None,
    ) -> None:
        """Mark a fetch-run record as finished with its outcome metadata."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    """
                    UPDATE artist_fetch_runs
                    SET
                        finished_at = CURRENT_TIMESTAMP,
                        status = ?,
                        neighbor_count = ?,
                        error_message = ?,
                        http_status = ?,
                        response_fingerprint = ?
                    WHERE id = ?
                    """,
                    (
                        status,
                        neighbor_count,
                        error_message,
                        http_status,
                        response_fingerprint,
                        run_id,
                    ),
                )
            else:
                cursor.execute(
                    """
                    UPDATE artist_fetch_runs
                    SET
                        finished_at = NOW(),
                        status = %s,
                        neighbor_count = %s,
                        error_message = %s,
                        http_status = %s,
                        response_fingerprint = %s
                    WHERE id = %s
                    """,
                    (
                        status,
                        neighbor_count,
                        error_message,
                        http_status,
                        response_fingerprint,
                        run_id,
                    ),
                )

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        """Fetch one fetch-run row by identifier."""
        with db.open_cursor(self.connection) as cursor:
            if db.is_sqlite_connection(self.connection):
                cursor.execute(
                    "SELECT * FROM artist_fetch_runs WHERE id = ?",
                    (run_id,),
                )
            else:
                cursor.execute(
                    "SELECT * FROM artist_fetch_runs WHERE id = %s",
                    (run_id,),
                )
            row = cursor.fetchone()
        return dict(row) if row is not None else None


def _format_sqlite_timestamp(value: datetime) -> str:
    """Format a UTC datetime in SQLite's default timestamp text shape."""
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _deserialize_crawl_job(row: dict[str, Any] | None) -> CrawlJobRecord | None:
    """Convert a queue row into a typed crawl-job record."""
    if row is None:
        return None

    normalized_row = dict(row)
    payload = normalized_row.get("payload") or {}
    if isinstance(payload, str):
        payload = json.loads(payload or "{}")

    return CrawlJobRecord(
        id=int(normalized_row["id"]),
        artist_mbid=UUID(str(normalized_row["artist_mbid"])),
        job_type=DISCOVERY_JOB_TYPE(normalized_row["job_type"]),
        priority=float(normalized_row["priority"]),
        status=str(normalized_row["status"]),
        attempts=int(normalized_row["attempts"]),
        run_after=(
            str(normalized_row["run_after"])
            if normalized_row.get("run_after") is not None
            else None
        ),
        claimed_at=(
            str(normalized_row["claimed_at"])
            if normalized_row.get("claimed_at") is not None
            else None
        ),
        finished_at=(
            str(normalized_row["finished_at"])
            if normalized_row.get("finished_at") is not None
            else None
        ),
        worker_id=(
            str(normalized_row["worker_id"])
            if normalized_row.get("worker_id") is not None
            else None
        ),
        last_error=(
            str(normalized_row["last_error"])
            if normalized_row.get("last_error") is not None
            else None
        ),
        payload=payload,
    )
