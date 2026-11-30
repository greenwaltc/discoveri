# Artist and title ranking rehearsal

On November 30, 2026, the artist-title branch ran v1 and v2 against the same 68,749 MusicBrainz entities in disposable Supabase. The cached core-format sample had 11,341 artists, 2,562 Album/EP groups and 54,846 recordings. Its compressed archive SHA-256 was `572cc5969c3704e17b3d64289de17e7be037ad99fe18f74b76e821607cae72f8`. The PostgREST client connected over loopback from the development Mac to Colima with PostgreSQL 17.12, four virtual CPUs and 7.7 GiB RAM. [Source sample and reproduction](2026-11-28-relational-throughput.md#parallel-bzip2-decoder)

## Relevance

- All ten parallel fixture queries returned their expected ordered identities. The intended first result changed in seven cases, including both field orders, limit 1/15/20, a title alias, a collaborator joined without a delimiter, and a repeated word. The synthetic exact-name collision kept its exact artist first. Within full text, both credited Kid A entities led the unrelated archive entry. [Parallel contract examples](../../contracts/search/examples/artist-title.yaml)
- On the repacked MusicBrainz sample, both directions of `Jeff Buckley Hallelujah` led with his recording `00232431-01bb-4bbe-89fd-1915e7a6ef9e`. The five other credited matches, including `2a158830-af76-4a73-b933-6c3f82514850`, remained eligible. This signal treats them as equally good artist/title matches. Both RPCs returned the same six hits. The fixture demonstrates movement within a tier. This MusicBrainz query demonstrates stability when candidates already match both fields.

## Round-trip latency

Each measured run used 20 concurrent clients and the [same eleven queries](search_latency.py), with two warmup cycles for each endpoint. Steady runs used 12 cycles per client. Import runs used 140 cycles per client. All four import runs overlapped ranking field construction, v1 index preparation and publication as confirmed by worker timestamps. Each new run used the same archived entity data with a separate fixture snapshot ID. The 48-hour retention rules kept the displaced generations during the rehearsal.

| Condition | RPC | p95 per repeated run | Requests per run | Errors |
|---|---|---:|---:|---:|
| Steady | v1 | 33.6, 33.6 ms | 2,640 | 0 |
| Steady | v2 | 35.6, 34.8 ms | 2,640 | 0 |
| During import | v1 | 205.0, 73.2 ms | 30,800 | 0 |
| During import | v2 | 126.2, 93.0 ms | 30,800 | 0 |

The import comparison varied substantially across repeats. Overall p95 met the 300 ms gate in each run. Per-query p95 for the shared `Radiohed` typo path reached **865 ms** in the first v1 import trial and **194 ms** in the slowest v2 trial. Treat the results as evidence for the sampled workload. Hosted latency, full-catalog cost and broad-query plans remain open for the combined release. [Acceptance criteria](../../project_plan/acceptance.md)

## Query plans and storage

- Direct `EXPLAIN (ANALYZE, BUFFERS)` of the RPC's inner retrieval statements used an index-only lookup for cached `ra` and a trigram bitmap index scan for `radiohed`. Within the full-text tier, `jeff buckley hallelujah` used the v1 full-text GIN index and the v2 ranking-terms GIN index. The v2 statement scored six current-generation candidates and used 213 shared buffer hits versus v1's 44. Legacy membership lookups were skipped for those six combined matches. For `right place`, the same v2 index produced two current-generation candidates, each checked against the legacy full-text document. The GIN scans also found entries for retained generations, which the generation filter removed before scoring.
- The first sample import produced revision 1 in 2.3 seconds for ranking fields and 7.1 seconds for all search preparation. The ranking document heap occupied 17,973,248 bytes and its indexes 14,966,784 bytes. The largest sampled drop in available VM disk during an import was **468 MiB**, including scratch, database growth, WAL and background activity. The disposable stack was removed after the runs.
- To repeat, load the same sample in disposable Supabase and point `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` at its public endpoint. Run `task search:benchmark -- --condition steady --rounds 12 --rpc-version v2` and repeat for v1. Use `--condition import --rounds 140` while importing a new copy of the sample. Confirm the overlap against the worker's `ranking_fields`, `prepared` and `published` events. Query `task relational:status` for `ranking_progress` on a local worker run. Retrying the same sealed candidate continues from its last committed MBID and counts.
