# Project Context: ListenBrainz Artist Similarity Graph Crawler

## Goal
Build a long-lived local crawler/synchronizer that reconstructs and maintains a local approximation of the ListenBrainz artist similarity graph using HTTP REST API calls.

## Strategic decision
We considered two approaches:

1. Reuse ListenBrainz local pipelines/codebase
2. Reconstruct the graph via HTTP API crawling

We are pivoting back to HTTP crawling because reusing the local ListenBrainz pipeline introduced too much complexity and undesirable architectural coupling. The HTTP strategy is preferred because it gives us cleaner boundaries, more control, and a design that better follows good software engineering principles.

## Core system concept
This is NOT a one-time batch scraper.
It is a long-lived, scheduler-driven graph synchronization crawler.

Mental model:
- local graph = current best-known state
- crawler = continuously explores, refreshes, and updates graph state
- API = external source of truth sampled incrementally

Important:
Do NOT implement this as naive endless BFS.
Implement it as a scheduler that repeatedly selects artists for:
- exploration of unseen graph regions
- refresh of stale known artists

## High-level architecture
Build these components:

1. API client
   - fetch similar artists for an artist MBID
   - retries, rate limits, timeouts
   - normalize responses

2. Graph store (PostgreSQL)
   - artists
   - similarity edges
   - crawl queue
   - fetch history

3. Scheduler
   - choose next artist to fetch
   - balance exploration and refresh
   - assign priority

4. Worker
   - claim one job
   - fetch API data
   - reconcile with local graph state
   - enqueue newly discovered artists
   - reschedule refreshes

5. Operations layer
   - config
   - logging
   - metrics
   - resumability
   - systemd service on Ubuntu

## Recommended stack
- OS: Ubuntu 24.04.4 LTS
- Python for app code
- PostgreSQL for durable graph state and queue
- systemd for long-running service management

Machine assumptions:
- Ubuntu Desktop
- 64 GB RAM
- AMD Ryzen 9
- 1 TB SSD

This is a single-node design for now.

## Key design principles
- Persistence first
- Restart safety first
- Keep boundaries clean
- Prefer modular scheduler/worker design
- Optimize later
- Avoid premature concurrency/async complexity

## Core data model ideas

### artists
Store one row per artist with crawl metadata such as:
- artist_mbid
- discovered_at
- last_fetched_at
- times_fetched
- times_changed
- last_change_at
- discovery_depth
- priority_score
- crawl_status

### artist_similarity_edges
Store edges with:
- source_artist_mbid
- target_artist_mbid
- similarity_score (if available)
- first_seen_at
- last_seen_at
- last_confirmed_at
- is_active

### crawl_queue
Store pending/scheduled jobs with fields like:
- artist_mbid
- job_type (exploration or refresh)
- priority
- run_after
- status
- attempts
- claimed_at
- worker_id

### artist_fetch_runs
Append-only fetch history:
- artist_mbid
- started_at
- finished_at
- status
- error message if any
- neighbor count
- content hash or response fingerprint if useful

## Reconciliation logic
For each fetched artist:

1. record fetch start
2. call API
3. normalize returned similar artists
4. compare returned neighbors against currently active local edges
5. classify:
   - new edges
   - existing unchanged edges
   - changed weights/ranks
   - missing previously known edges
6. upsert neighbor artists
7. upsert edge state
8. soft-retire missing edges only after repeated misses or enough staleness
9. update source artist metadata
10. enqueue newly discovered artists if not already scheduled

Important:
Do not hard-delete edges immediately when absent in one fetch.
Use soft-delete / stale-retirement logic.

## Scheduler policy
Do NOT use runtime BFS as the control model.

Use a priority scheduler.

Priority signals can include:
- never fetched
- stale since last fetch
- high-value / central / high-degree artists
- historically volatile artists
- queue age
- discovery depth
- under-covered regions

Maintain explicit balance between:
- exploration jobs
- refresh jobs

Suggested early policy:
- 70% exploration
- 30% refresh

Later, after coverage grows:
- 30% exploration
- 70% refresh

## Failure modes to guard against
1. Frontier explosion
   - dedupe aggressively
   - queue caps
   - priority expiration for low-value jobs

2. Drift into low-value regions
   - downweight fringe artists
   - prioritize high-yield regions

3. Re-fetch churn
   - adaptive refresh intervals

4. Bad transient API responses
   - do not immediately remove edges
   - require repeated misses / staleness before retirement

5. Infinite activity with weak progress
   - measure yield continuously

## Metrics to track
From day one:
- total artists known
- total active edges
- queue depth
- successful fetches
- failed fetches
- new artists per day
- new edges per day
- changed edges per day
- average neighbors returned
- stale artist count
- fetch latency
- new nodes per 1000 API calls
- new edges per 1000 API calls
- changed edges per refresh
- queue growth rate
- percent refreshed in last 7 / 30 days

## Recommended implementation phases

### Phase 1
Lock architecture and project structure.

### Phase 2
Set up environment:
- Python
- virtualenv
- PostgreSQL
- repo layout

Suggested layout:

listenbrainz_graph/
  app/
    __init__.py
    config.py
    db.py
    models.py
    api.py
    scheduler.py
    worker.py
    reconcile.py
    metrics.py
    main.py
  sql/
    001_init.sql
  scripts/
    seed_artists.py
    inspect_queue.py
    inspect_metrics.py
  logs/
  .env
  requirements.txt
  README.md

### Phase 3
Define PostgreSQL schema.

### Phase 4
Build minimal API client.

### Phase 5
Build one-shot test:
- fetch one artist
- print normalized neighbors

### Phase 6
Implement reconciliation logic.

### Phase 7
Implement crawl queue and atomic job claiming.

### Phase 8
Implement single-worker infinite loop.

### Phase 9
Implement seeding script.

### Phase 10
Add logging and metrics.

### Phase 11
Install as systemd service.

### Phase 12
Tune and optionally add concurrency.

## Recommended exact implementation order
1. create repo and venv
2. install PostgreSQL and create database
3. write initial schema
4. write DB connection layer
5. write minimal API client
6. write single-artist fetch test
7. write reconciliation logic
8. write queue + claim logic
9. write worker loop
10. write seed loader
11. test crash/restart behavior
12. add logs/metrics
13. create systemd service
14. only then consider multi-worker support

## Explicit “do not do yet” list
Avoid early:
- distributed architecture
- Kafka
- graph DB as primary store
- Kubernetes / orchestration
- premature async complexity
- advanced ranking heuristics before core correctness

## First milestone
Given one seed artist MBID:
- fetch neighbors
- persist artists and edges
- enqueue discovered artists
- resume safely after restart

## Second milestone
Worker runs continuously and balances:
- exploration
- refresh

## Third milestone
Crawler refreshes known artists and safely retires stale edges over time.

## Current implementation direction
We were about to start with:
- initial project structure
- requirements.txt
- sql/001_init.sql
- minimal Python DB layer

## Guidance for Codex
Please help implement this incrementally and keep the architecture modular.
Prefer simple, production-sane code over clever code.
Favor idempotency, restart safety, and clean separation of concerns.
When adding code:
- keep files small and focused
- document invariants
- use transactions carefully
- prepare for later multi-worker support with PostgreSQL row-claiming patterns like FOR UPDATE SKIP LOCKED
- assume this will run long-lived under systemd

## Immediate next task
Start by generating:
1. project directory structure
2. requirements.txt
3. app/config.py
4. sql/001_init.sql
5. minimal app/db.py

Then we will iterate from there.