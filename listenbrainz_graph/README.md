# ListenBrainz Graph

This repository contains a local crawler prototype for reconstructing and maintaining a local approximation of the ListenBrainz artist similarity graph.

The codebase is still in the early phases. Right now the repo focuses on:

- a minimal ListenBrainz similar-artists API client
- a minimal MusicBrainz artist MBID lookup script
- a PostgreSQL-first schema and repository layer
- an in-memory SQLite compatibility layer for offline persistence tests
- queue claiming, reconciliation, and a single-worker crawl loop
- one-shot fetch and verification scripts for development

This README is a living document and should evolve as the crawler grows.

## Current Status

The best progress snapshot lives in [Roadmap_progress.md](/Users/cameron/projects/discoveri/listenbrainz_graph/Roadmap_progress.md).

The source roadmap and implementation intent live in [Roadmap.md](/Users/cameron/projects/discoveri/listenbrainz_graph/Roadmap.md).

## Requirements

- Python 3.14-compatible environment
- local virtualenv at `.venv`
- `task` CLI installed if you want to use the Taskfile

Python dependencies are listed in [requirements.txt](/Users/cameron/projects/discoveri/listenbrainz_graph/requirements.txt).

## Setup

Create a virtualenv if needed:

```bash
python3 -m venv .venv
```

Install dependencies:

```bash
task install
```

If you do not use `task`, the equivalent command is:

```bash
./.venv/bin/pip install -r requirements.txt
```

## Taskfile Commands

List available tasks:

```bash
task
```

Run syntax checks and tests:

```bash
task verify
```

Run syntax checks, tests, and coverage in one pass:

```bash
task verify-all
```

Run tests only:

```bash
task test
```

Syntax-check the Python modules:

```bash
task compile
```

Run a coverage report:

```bash
task coverage
```

Write HTML coverage output to `htmlcov/`:

```bash
task coverage-html
```

Profile the test suite and print cumulative hot spots:

```bash
task profile-test
```

Save a profiler snapshot to `logs/test-suite.prof`:

```bash
task profile-test-file
```

Run the main worker loop:

```bash
task run-worker
```

Process at most one due crawl job and exit:

```bash
task run-worker-once
```

## MusicBrainz Artist Lookup

Search MusicBrainz for artist MBIDs by name substring:

```bash
task search-artist -- radiohead
```

Example output:

```text
Radiohead    a74b1b7f-71a5-4011-9441-d0b5e4122711    (score=100 | type=Group | country=GB)
```

This is useful for finding seed artist MBIDs before hitting the ListenBrainz similar-artists endpoint.

Incrementally map a JSON seed list to `data/artist_mbids.jsonl`:

```bash
task map-artist-seeds
```

The seed-mapping script now:

- reads artist names from `data/artist_seed_list_name_only.json`
- checks `data/artist_mbids.jsonl` first for an exact existing `artist_name`
- skips artists that are already present in the JSONL output
- queries MusicBrainz one artist at a time
- rate-limits requests by default to avoid hammering the API
- appends each new result immediately so reruns resume from partial progress

## ListenBrainz One-Shot Fetch

Fetch similar artists for one artist MBID:

```bash
task fetch-once -- a74b1b7f-71a5-4011-9441-d0b5e4122711
```

The one-shot fetch currently:

- uses the live ListenBrainz dataset-hoster endpoint
- defaults to the production-style algorithm currently recommended by ListenBrainz staff
- limits output to 25 neighbors by default

Override the neighbor cap if needed:

```bash
task fetch-once -- --max-neighbors 10 a74b1b7f-71a5-4011-9441-d0b5e4122711
```

## In-Memory Persistence Verification

Fetch once, persist the source artist and edges into the in-memory database, and read them back:

```bash
task fetch-once-verify -- a74b1b7f-71a5-4011-9441-d0b5e4122711
```

This prints a JSON document that includes:

- the fetched neighbor rows
- the stored source artist row
- the stored similarity edges
- the stored fetch-run record
- simple counts from the in-memory database

This path is meant for development verification. It does not write to PostgreSQL.

## Worker Loop

The application now includes a single-worker crawl loop driven by the `crawl_queue` table.

Run one iteration:

```bash
task run-worker-once
```

Run continuously:

```bash
task run-worker
```

The worker currently:

- claims one due queue job atomically
- marks it `claimed`
- records a fetch-run start
- fetches similar artists from ListenBrainz
- reconciles the response into artists, edges, fetch history, and newly discovered exploration jobs
- marks the processed queue job `completed` or `failed`
- schedules a future `refresh` job for successfully fetched source artists

For local development, the default database backend is an in-memory SQLite database. For later deployment, set `DATABASE_BACKEND=postgres`.

## Configuration

The app reads settings from environment variables and optionally from `.env`.

Current supported settings include:

- `DATABASE_BACKEND`
- `LISTENBRAINZ_BASE_URL`
- `REQUEST_TIMEOUT_SECONDS`
- `REQUEST_MAX_RETRIES`
- `REQUEST_BACKOFF_SECONDS`
- `REQUEST_MIN_INTERVAL_SECONDS`
- `QUEUE_CLAIM_TIMEOUT_SECONDS`
- `REFRESH_INTERVAL_SECONDS`
- `REFRESH_JOB_PRIORITY`
- `DB_HOST`
- `DB_PORT`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`
- `DB_SSLMODE`
- `WORKER_ID`
- `POLL_INTERVAL_SECONDS`

Defaults are defined in [app/config.py](/Users/cameron/projects/discoveri/listenbrainz_graph/app/config.py).

## Testing

The test suite is fully offline and does not require a running PostgreSQL instance.

It covers:

- the ListenBrainz API client normalization path
- the MusicBrainz search helper
- DB helper functions
- repository persistence behavior against the in-memory database
- reconciliation logic
- queue claiming and terminal queue state transitions
- the one-shot fetch verification flow
- the single-worker loop and main entrypoint

Run the full suite with:

```bash
task test
```

For line-by-line coverage:

```bash
task coverage
```

For a quick performance profile of the test suite:

```bash
task profile-test
```

## Project Layout

```text
listenbrainz_graph/
  app/
  scripts/
  sql/
  tests/
  Taskfile.yml
  Roadmap.md
  Roadmap_progress.md
  README.md
```

## Notes

- Production persistence is still PostgreSQL-first.
- The SQLite support exists so local development and tests can run without a PostgreSQL server.
- The worker loop is implemented, but broader scheduler heuristics, metrics, seeding utilities, and service management are still ahead.
