# Text-quality ranking rehearsal

On November 30, 2026, Guide 1 and Guide 2 each ran in disposable Supabase on the same 68,749-entity core sample. The archive SHA-256 was `572cc5969c3704e17b3d64289de17e7be037ad99fe18f74b76e821607cae72f8`. The development Mac sent HTTP requests over loopback to PostgreSQL 17.12 and PostgREST in Colima with four virtual CPUs and 7.7 GiB RAM. [Sample and environment](2026-11-30-artist-title-ranking.md)

## Relevance

- All nine text-quality cases matched the expected identities and order. Eight first hits changed. The exact-name and exact-alias winners kept their precedence for `night signals`. The high-MBID `copper echo` phrase won at limits 1 and 20 after falling outside Guide 1's first 20. The EP won the same-MBID tie with the recording. The typo pair moved from *Satelline* to *Satellite*. Their normalized title scores for `satelite` were 0.556 and 0.727. [Parallel contract cases](../../contracts/search/examples/text-quality.yaml)
- On the MusicBrainz sample, the first three `Radiohed` hits moved from *Radio Moscow* and two radio edits to three recordings credited to Radiohead. The first matched identity was `1c130d70-e3bf-44bc-86fb-76f0c0c8ac95`. Typo scoring uses the prepared search text, so an artist credit can make a recording a strong typo hit. Ranking among equally similar hits still uses MBID and type. `Right Place` and `Hallelujah Jeff Buckley` kept their first hits.
- The artist/title cases, v1 regressions and cached/live short queries passed. When exact hits filled the result limit, the RPC succeeded with the full-text scorer's permission temporarily revoked. Requesting one extra result reached the scorer.

## Query plans and preparation

The test ran `EXPLAIN (ANALYZE, BUFFERS)` directly on the inner SQL statements against one populated catalog with a retained generation. The `right place` full-text lookup found two current-generation candidates. The broader `of the` full-text statement had 1,976 eligible current-generation candidates. In both versions, the planner used the prepared term GIN index. The broader sort used top-N heapsort with 26 KiB in Guide 1 and 28 KiB in Guide 2. Guide 1's first plan run read 1,537 shared blocks and warmed the cache for Guide 2, so those elapsed times reflect different cache conditions.

Both typo readers used the existing trigram GIN index. `Radiohed` admitted 680 current-generation candidates. The isolated statement took 12.5 ms in Guide 1 and 17.2 ms with the additional similarity sort. Guide 2 used top-N heapsort and 28 KiB for the final sort. The `zzxqpk` no-hit probe admitted zero candidates in both versions.

The migration changes functions only. A populated upgrade kept the same active generation, selected revision 1, document counts and relation files for ranking documents, the term index and prefix winners. Both fresh loads used 33,046,528 bytes for ranking documents and their indexes. The combined catalog build in Guide 3 can reuse revision 1 and the current short-prefix winners.

## Round-trip latency

The benchmark used the same eleven queries for each variant, with 20 concurrent clients. Each steady trial used 20 cycles per client after a warmup. Import trials used 85 cycles. Worker timestamps confirmed overlap with ranking field construction, indexing and publication. New imports had distinct fixture IDs and identical entity data. [Benchmark driver](search_latency.py)

| Reader | Steady p95 | Import p95 | Errors |
|---|---:|---:|---:|
| Guide 1 | 34.2, 30.8 ms | 368.6, 253.1 ms | 0 |
| Guides 1 and 2 | 110.3, 113.0 ms | 339.9, 230.4 ms | 0 |

Each row aggregates two trials per condition. Each steady trial completed 4,400 requests. Each import trial completed 18,700 requests. Both readers exceeded the 300 ms target on their first import trial. The second trial for each reader met it. Import throughput was 268–305 responses per second for both readers. The largest observed VM disk reduction was 455 MiB during the first Guide 1 import and 454 MiB during the first Guide 2 import. That measurement includes scratch, retained data, WAL and other VM activity.

The initial steady trials ran on separate disposable stacks. A follow-up alternated both SQL readers on the same active generation after the imports and with identical retained data. Steady p95 was 64.8 and 63.4 ms for Guide 1, and 79.6 and 80.2 ms for Guide 2. The comparable runs show a steady-state cost of about 15–17 ms at p95 on this workload. All four paired trials completed 4,400 requests with zero errors.

The two typo-path probes, `Radiohed` and `zzxqpk`, had the highest per-query p95 during imports, even though `zzxqpk` had no candidates to score. Guide 2's `Radiohed` p95 was 923 and 890 ms across the two import trials. The combined release needs another import-latency rehearsal, including the existing trigram path under contention. [Acceptance criteria](../../project_plan/acceptance.md)

To reproduce, use the same sample and a disposable Supabase database for each variant. Run `task search:benchmark -- --condition steady --rounds 20 --rpc-version v2`. Run with `--condition import --rounds 85` while a worker imports the next repacked copy, then compare the HTTP measurement window with its preparation and publication events.
