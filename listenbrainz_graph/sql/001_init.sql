BEGIN;

CREATE TABLE IF NOT EXISTS artists (
    artist_mbid UUID PRIMARY KEY,
    discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_fetched_at TIMESTAMPTZ,
    times_fetched INTEGER NOT NULL DEFAULT 0 CHECK (times_fetched >= 0),
    times_changed INTEGER NOT NULL DEFAULT 0 CHECK (times_changed >= 0),
    last_change_at TIMESTAMPTZ,
    discovery_depth INTEGER CHECK (discovery_depth >= 0),
    priority_score DOUBLE PRECISION NOT NULL DEFAULT 0,
    crawl_status TEXT NOT NULL DEFAULT 'discovered',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT artists_crawl_status_check CHECK (
        crawl_status IN ('discovered', 'queued', 'fetched', 'stale', 'error')
    )
);

CREATE TABLE IF NOT EXISTS artist_similarity_edges (
    source_artist_mbid UUID NOT NULL REFERENCES artists (artist_mbid) ON DELETE CASCADE,
    target_artist_mbid UUID NOT NULL REFERENCES artists (artist_mbid) ON DELETE CASCADE,
    similarity_score DOUBLE PRECISION,
    similarity_rank INTEGER CHECK (similarity_rank IS NULL OR similarity_rank > 0),
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    consecutive_misses INTEGER NOT NULL DEFAULT 0 CHECK (consecutive_misses >= 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_artist_mbid, target_artist_mbid),
    CONSTRAINT artist_similarity_edges_not_self CHECK (
        source_artist_mbid <> target_artist_mbid
    )
);

CREATE TABLE IF NOT EXISTS crawl_queue (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    artist_mbid UUID NOT NULL REFERENCES artists (artist_mbid) ON DELETE CASCADE,
    job_type TEXT NOT NULL,
    priority DOUBLE PRECISION NOT NULL DEFAULT 0,
    run_after TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    claimed_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    worker_id TEXT,
    last_error TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT crawl_queue_job_type_check CHECK (
        job_type IN ('exploration', 'refresh')
    ),
    CONSTRAINT crawl_queue_status_check CHECK (
        status IN ('pending', 'claimed', 'completed', 'failed', 'cancelled')
    )
);

CREATE TABLE IF NOT EXISTS artist_fetch_runs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    artist_mbid UUID NOT NULL REFERENCES artists (artist_mbid) ON DELETE CASCADE,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'started',
    error_message TEXT,
    http_status INTEGER,
    neighbor_count INTEGER CHECK (neighbor_count IS NULL OR neighbor_count >= 0),
    response_fingerprint TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT artist_fetch_runs_status_check CHECK (
        status IN ('started', 'succeeded', 'failed', 'timeout')
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS crawl_queue_open_job_idx
    ON crawl_queue (artist_mbid, job_type)
    WHERE status IN ('pending', 'claimed');

CREATE INDEX IF NOT EXISTS artists_last_fetched_idx
    ON artists (last_fetched_at);

CREATE INDEX IF NOT EXISTS artists_crawl_status_idx
    ON artists (crawl_status);

CREATE INDEX IF NOT EXISTS artists_priority_score_idx
    ON artists (priority_score DESC);

CREATE INDEX IF NOT EXISTS artist_similarity_edges_active_idx
    ON artist_similarity_edges (source_artist_mbid, is_active, similarity_rank);

CREATE INDEX IF NOT EXISTS artist_similarity_edges_target_idx
    ON artist_similarity_edges (target_artist_mbid);

CREATE INDEX IF NOT EXISTS crawl_queue_claim_idx
    ON crawl_queue (status, run_after, priority DESC, id)
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS crawl_queue_worker_idx
    ON crawl_queue (worker_id, status);

CREATE INDEX IF NOT EXISTS artist_fetch_runs_artist_started_idx
    ON artist_fetch_runs (artist_mbid, started_at DESC);

COMMIT;
