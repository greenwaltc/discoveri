# Testing, relevance and benchmarks

Test each guarantee at the smallest boundary that can establish it. Use real PostgreSQL for locks, indexes and grants, a controllable Dart repository for edit races and local files for decoder failures. Keep a small end-to-end fixture to prove those components agree.

| Layer | Exercise | Evidence |
|---|---|---|
| Pure Dart and Python | URI construction, typed decoding, filtering, credit order, deduplication and malformed records | Deterministic cases with expected outputs and explicit failure assertions |
| Flutter widgets | Typing, debounce, state changes, stale responses, keyboard focus, retry and selection | Controlled completion order and simulated time, including a late error after clearing |
| SQL in `supabase/tests/` | Keys, publication guards, rollback, expiry, query bounds, ranking and privileges | Freshly migrated local Supabase and, for concurrency, independent database sessions |
| Integration in `tests/integration/` | Source fixture → worker CLI → publication → Supabase Data API → typed ranked hits | Known MBIDs and order as anonymous and authenticated clients, plus denied private reads and writes |
| Deployment | Built images, rendered overlays, migration failure and retry, fixture Job and public search | Disposable kind run and Argo CD reconciliation evidence for release ordering |
| Staging and devices | Real HTTPS route, identity isolation, web/iOS/Android interaction and representative load | Environment, artifact versions, observed results and benchmark report |

Use the Supabase CLI with pgTAP for database assertions and application-level requests for end-to-end access checks. A successful query as a database owner cannot establish a client's permissions. [Supabase testing guidance](https://supabase.com/docs/guides/local-development/testing/overview)

## Shared cases

Store source snippets in `tests/fixtures/musicbrainz/` and YAML representations of public RPC requests and responses in `contracts/search/`. Version relevance cases with expected MBIDs, groups and ordering constraints. Use deterministic IDs and times. Compare decoded payloads and preserve array order. Record a reason for changes to expected rankings so a regression cannot disappear in a regenerated fixture.

- Include one recording on two editions and a distinct live performance. Include a single, an EP and an album. Assert that Songs deduplicates the repeated recording and Albums contains only eligible release groups.
- Include aliases, accented and non-Latin names, a collaboration with ordered credits, identical titles and a missing relationship. Check normalized retrieval and original display text.
- Cover exact, short prefix, artist-plus-title, eligible typo and empty results. Probe trimmed query lengths 0, 1, 2, 128 and 129, and omitted, minimum, maximum and out-of-range limits. Check exact priority, stable ties and global v2 bounds and v1 bounds per group.
- Publish snapshot A, interrupt B and search as A remains active. Retry B with renamed credits and removals, then roll back. Use barriers or controlled sessions to overlap readers, stale writers and expiry with a switch. Assert each response is wholly A or wholly B. Re-run the published input to verify idempotence.
- Exercise both import modes on the same tiny fixtures. Verify collaborator credits and unrelated-record exclusion in subset mode, rejection of missing or empty allowlists, and automatic inclusion of a new artist MBID in full mode. Verify the manifest and replay identity distinguish the two modes. [Import acceptance cases](../../project_plan/acceptance.md)
- Isolate disposable state per test run. Hold back external network access for fixture tests, bound waits and report the failed phase, seed and run IDs. Investigate flaky timing or leaked state before accepting a rerun as evidence.

## Performance and relevance decision

Use `tests/performance/` for a reproducible workload and report. Drive the same versioned query mix from a stated client location against the representative staging catalog with **20 concurrent simulated users**. Measure from client dispatch to receipt of the complete RPC response, including the network and excluding the 200 ms UI debounce. Exercise steady-state reads and reads during an actual import that includes index building and publication.

| Record for each condition | Decision |
|---|---|
| Revision, query mix, location, Supabase region and tier, catalog size, warm-up, duration, concurrency and request rate | Compare like workloads and identify limitations of a run |
| Successful requests, errors, timeouts and client-observed p95 | Require v2 p95 **at or below 300 ms** in each condition, preferably **below 200 ms**. Record the v1 difference for comparison. Report failures separately so they cannot improve the result silently. |
| Expected global v2 order and v1 hits per group, exact priority and deterministic ordering | Review relevance changes case by case before accepting tuning |
| Import phase timings, peak database and scratch bytes, CPU, memory and total worker runtime | Estimate expansion cost and resource headroom with concurrent generations |

Record the size and build cost of any precomputed search data. Inspect inner retrieval plans for buffer work, temporary work and skipped tiers. Align timestamps with import phases so a short index-build or publication slowdown is visible. When a target is missed, inspect plans, ranking weights and contention, change one factor where feasible and replay the same workload. Use representative results to decide when to expand the catalog or revisit a search backend. [Acceptance plan](../../project_plan/acceptance.md)
