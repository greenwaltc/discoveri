# Roadmap Progress

## Snapshot Date
2026-04-13

## Summary
This file tracks concrete progress against [Roadmap.md](/Users/cameron/projects/discoveri/listenbrainz_graph/Roadmap.md) so the project state stays easy to recover across longer conversations.

## Completed
- Phase 1 is partially complete: the project structure has been created and the crawler is still intentionally modular.
- Phase 2 is partially complete: Python package layout, dependency file, `app/config.py`, and `app/db.py` exist.
- Phase 3 is started and effectively covered for the initial milestone: [sql/001_init.sql](/Users/cameron/projects/discoveri/listenbrainz_graph/sql/001_init.sql) defines the first-pass schema for artists, similarity edges, crawl queue, and fetch runs.
- A repository layer now exists in [app/repositories.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/repositories.py) to keep SQL access centralized.
- Typed app models now exist in [app/models.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/models.py) for API normalization and fetch-related records.
- Phase 4 is complete: [app/api.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/api.py) now provides a minimal ListenBrainz similar-artists client with retries, synchronous rate limiting, timeout handling, live endpoint support, and response normalization.
- Phase 5 is complete: [app/fetch_once.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/fetch_once.py) and [scripts/fetch_artist_once.py](/Users/cameron/projects/discoveri/listenbrainz_graph/scripts/fetch_artist_once.py) provide a one-shot fetch path that can print normalized neighbors for a single artist MBID and optionally verify an in-memory persistence round trip.
- Phase 6 is complete: [app/reconcile.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/reconcile.py) now classifies fetched neighbors against active local edges, upserts artists and edges, soft-marks missing edges before retirement, records fetch-run success metadata, updates source artist fetch/change counters, and enqueues newly discovered artists for later exploration.
- Phase 7 is complete: [app/repositories.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/repositories.py) now includes queue job claiming with PostgreSQL `FOR UPDATE SKIP LOCKED` support, SQLite-compatible claim behavior for local development, terminal queue state transitions, stale-claim recovery, and refresh scheduling support through `run_after`.
- Phase 8 is complete: [app/worker.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/worker.py), [app/main.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/main.py), and [main.py](/Users/cameron/projects/discoveri/listenbrainz_graph/main.py) now provide a single-worker loop that claims jobs, records fetch-run starts, calls the ListenBrainz API, reconciles responses, marks queue jobs completed or failed, and schedules future refresh jobs.
- Phase 9 is complete: [app/main.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/main.py) seeds artists on startup via `seed_artist_jobs`, which reads MBIDs from a JSONL file (default `data/artist_mbids.jsonl`), upserts new artist rows, and batches exploration jobs onto the crawl queue before the worker runs.
- Offline automated tests now cover DB helpers, SQLite-backed persistence, repositories, API normalization, rate limiting, and the one-shot fetch path in [tests/test_db.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_db.py), [tests/test_repositories.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_repositories.py), [tests/test_api.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_api.py), and [tests/test_fetch_once.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_fetch_once.py).
- Reconciliation is covered by both mocked orchestration tests and schema-backed in-memory integration tests in [tests/test_reconcile.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_reconcile.py), including new-edge discovery, queue seeding, changed-edge updates, and soft-retirement after repeated misses.
- Queue claiming, worker processing, the main entrypoint, and JSONL startup seeding (`seed_artist_jobs`) are covered by mocked and SQLite-backed tests in [tests/test_repositories.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_repositories.py), [tests/test_repositories_postgres.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_repositories_postgres.py), [tests/test_worker.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_worker.py), and [tests/test_main.py](/Users/cameron/projects/discoveri/listenbrainz_graph/tests/test_main.py).

## In Progress
- The test suite now uses a real in-memory SQLite database initialized from [sql/001_init.sql](/Users/cameron/projects/discoveri/listenbrainz_graph/sql/001_init.sql) through a narrow compatibility layer, so repository and DB tests exercise actual persistence without requiring a live PostgreSQL instance.
- The first milestone is now satisfied in both one-shot and worker-driven form: a queued artist can be fetched, reconciled into local artists and edges, enqueue newly discovered artists, and be resumed safely after interruptions via stale-claim recovery.
- The second milestone is partially satisfied because the worker loop now handles both exploration and refresh jobs, but explicit scheduling policy and balancing heuristics are still very simple and priority-driven.

## Not Started Yet
- Phase 10 metrics and logging layer.
- Phase 11 systemd service definition.
- Phase 12 tuning and optional concurrency.

## Notes
- The current shape still follows the roadmap guidance to prefer persistence-first design, clean boundaries, and simple single-node operation.
- Queue schema/index choices already leave room for later `FOR UPDATE SKIP LOCKED` job claiming.
