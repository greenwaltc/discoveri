# ListenBrainz Graph

A long-lived, scheduler-driven crawler that reconstructs and maintains a local approximation of the ListenBrainz artist similarity graph.

Rather than a one-time BFS scrape, the crawler treats the local PostgreSQL graph as the current best-known state and continuously samples the ListenBrainz API to explore unseen regions and refresh stale ones. The design is persistence-first and restart-safe: every job, fetch, and edge transition is durable, so the worker can be killed and resumed at any point.

## What's implemented

- **API client** ([app/api.py](app/api.py)) — ListenBrainz similar-artists client with retries, synchronous rate limiting, timeouts, and response normalization.
- **Graph store** ([sql/](sql/), [app/repositories.py](app/repositories.py)) — PostgreSQL-first schema for artists, similarity edges, crawl queue, and fetch history, with a centralized repository layer. An in-memory SQLite compatibility layer lets tests and local development run without a PostgreSQL server.
- **Reconciliation** ([app/reconcile.py](app/reconcile.py)) — classifies fetched neighbors against active local edges (new / unchanged / changed / missing), upserts artists and edges, soft-retires missing edges only after repeated misses, and enqueues newly discovered artists.
- **Queue + worker** ([app/worker.py](app/worker.py)) — atomic job claiming (`FOR UPDATE SKIP LOCKED` on PostgreSQL), stale-claim recovery, a single-worker loop that processes exploration and refresh jobs, and refresh scheduling via `run_after`.
- **Seeding** ([app/main.py](app/main.py)) — on startup, seeds artists from a JSONL MBID file (default `data/artist_mbids.jsonl`) and batches exploration jobs onto the crawl queue.
- **Logging + metrics** ([app/logging_config.py](app/logging_config.py), [app/metrics.py](app/metrics.py)) — structured JSON logging to stderr and optionally a per-run log file, in-process runtime counters with periodic snapshots, and SQL-backed KPI inspection with daily rollups via [scripts/inspect_metrics.py](scripts/inspect_metrics.py).
- **Helper scripts** ([scripts/](scripts/)) — MusicBrainz artist MBID search, incremental seed-name-to-MBID mapping, and one-shot fetch/verification tools.

Detailed design intent lives in [Roadmap.md](Roadmap.md); the current progress snapshot lives in [Roadmap_progress.md](Roadmap_progress.md). Still ahead: richer scheduler heuristics, Prometheus/OpenTelemetry export ([Phase 10 Part B](Roadmap_Phase10_implementation_plan.md)), systemd service management, and tuning/concurrency.

## Requirements

- Python 3.14-compatible environment with a local virtualenv at `.venv`
- PostgreSQL (for real crawling; tests and local development can use in-memory SQLite)
- [Task](https://taskfile.dev/) CLI (optional, but the commands below assume it)

Python dependencies are pinned in [requirements.txt](requirements.txt).

## Setup

```bash
python3 -m venv .venv
task install          # or: ./.venv/bin/pip install -r requirements.txt
```

Copy the environment template and adjust values:

```bash
cp .env.example .env
```

For PostgreSQL, create the database and apply the schema files in order:

```bash
psql -d discoveri_listenbrainz_graph -f sql/001_init.sql
psql -d discoveri_listenbrainz_graph -f sql/002_artist_metadata.sql
```

## Running the crawler

```bash
task run-worker        # run the worker loop continuously
task run-worker-once   # claim and process at most one due job, then exit
```

Each worker iteration claims one due queue job atomically, records a fetch-run start, fetches similar artists from ListenBrainz, reconciles the response into artists/edges/fetch history, enqueues newly discovered artists, marks the job `completed` or `failed`, and schedules a future `refresh` job for successfully fetched artists.

On startup the worker also seeds exploration jobs from `data/artist_mbids.jsonl` (disable with `SEED_ARTISTS_FROM_JSONL=false`).

## Seeding and development scripts

Search MusicBrainz for artist MBIDs by name substring:

```bash
task search-artist -- radiohead
# Radiohead    a74b1b7f-71a5-4011-9441-d0b5e4122711    (score=100 | type=Group | country=GB)
```

Incrementally map a seed list of artist names (`data/artist_seed_list_name_only.json`) to MBIDs in `data/artist_mbids.jsonl`. The script skips already-mapped names, rate-limits MusicBrainz requests, and appends results immediately so reruns resume from partial progress:

```bash
task map-artist-seeds
```

Fetch similar artists once for a single MBID (live ListenBrainz endpoint, 25-neighbor default cap):

```bash
task fetch-once -- a74b1b7f-71a5-4011-9441-d0b5e4122711
task fetch-once -- --max-neighbors 10 a74b1b7f-71a5-4011-9441-d0b5e4122711
```

Fetch once and verify a full persistence round trip against the in-memory database (prints fetched neighbors, stored rows, and counts as JSON; never writes to PostgreSQL):

```bash
task fetch-once-verify -- a74b1b7f-71a5-4011-9441-d0b5e4122711
```

## Observability

Logs are structured JSON by default (set `LOG_FORMAT=text` for human-readable lines) and always go to stderr. With `LOG_TO_FILE=true`, each process run also writes a fresh (truncated-on-start) log file at `LOG_FILE` (default `logs/app.log`). The worker emits a cumulative counter snapshot at most once per minute.

Inspect SQL-backed KPIs (totals, queue depth by status, per-day fetch outcomes, and other daily rollups):

```bash
./.venv/bin/python scripts/inspect_metrics.py          # human-readable
./.venv/bin/python scripts/inspect_metrics.py --json   # for tooling
```

## Configuration

Settings are read from environment variables, optionally populated from a repo-root `.env` file (real environment variables take precedence). See [.env.example](.env.example) for the full annotated list and [app/config.py](app/config.py) for defaults. Highlights:

| Variable | Purpose |
|---|---|
| `DATABASE_BACKEND` | `postgres` (default) or `sqlite_memory` for offline development |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_SSLMODE` | PostgreSQL connection |
| `LISTENBRAINZ_BASE_URL` | ListenBrainz labs API base URL |
| `REQUEST_TIMEOUT_SECONDS` / `REQUEST_MAX_RETRIES` / `REQUEST_BACKOFF_SECONDS` / `REQUEST_MIN_INTERVAL_SECONDS` | HTTP client behavior and rate limiting |
| `WORKER_ID` / `POLL_INTERVAL_SECONDS` / `QUEUE_CLAIM_TIMEOUT_SECONDS` | Worker identity and loop timing |
| `REFRESH_INTERVAL_SECONDS` / `REFRESH_JOB_PRIORITY` | Refresh scheduling (default refresh interval: 7 days) |
| `CRAWL_QUEUE_PENDING_LIMIT` | Cap on pending exploration jobs to guard against frontier explosion |
| `SEED_ARTISTS_FROM_JSONL` | Toggle startup seeding from `data/artist_mbids.jsonl` |
| `LOG_LEVEL` / `LOG_FORMAT` / `LOG_TO_FILE` / `LOG_FILE` | Logging behavior |

## Testing

The test suite is fully offline: it runs against a real in-memory SQLite database initialized from the SQL schema through a narrow compatibility layer, so no PostgreSQL server is needed. Coverage spans the API client, MusicBrainz helpers, DB layer, repositories, reconciliation, queue claiming, the worker loop, seeding, logging, and metrics.

```bash
task test           # full suite, verbose
task verify         # syntax checks + tests
task verify-all     # syntax checks + tests + coverage report
task coverage       # line-by-line coverage
task coverage-html  # HTML coverage report in htmlcov/
task profile-test   # cProfile hot spots for the suite
```

Run `task` with no arguments to list all available tasks.

## Project layout

```text
listenbrainz_graph/
  app/          crawler application code (config, db, api, reconcile, worker, metrics, ...)
  scripts/      operational and development CLI scripts
  sql/          PostgreSQL schema and migrations (apply in numeric order)
  tests/        offline unit and integration tests
  data/         seed artist names and mapped MBIDs
  logs/         per-run log files (when LOG_TO_FILE=true)
  Taskfile.yml  task runner commands
  Roadmap.md    design intent and phase plan
```

## Notes

- Production persistence is PostgreSQL-first; SQLite support exists solely so local development and tests run without a server.
- This is deliberately a single-node, single-worker design for now. The queue schema already supports `FOR UPDATE SKIP LOCKED`, leaving room for multi-worker support later.
