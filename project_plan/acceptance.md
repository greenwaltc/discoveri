# Acceptance and benchmarks

Keep a small, deterministic fixture for correctness and a larger representative catalog for performance. The acceptance suite exercises public contracts, so Flutter, SQL and ETL can each be tested against the same examples.

| Fixture or scenario | Observable result |
|---|---|
| A track appearing on two editions and a distinct live recording | One result per recording MBID. Both performances remain searchable. |
| An album, an EP and a single with similar names | The album and EP appear in Albums. The single's recording can appear in Songs. |
| An alias, accented name, non-Latin title and collaboration | Relevant entities can be found by their indexed forms. Display preserves original text and credits. |
| An exact title, a short prefix and a longer typo | Exact entity matches lead across all types. Short queries use prefix/exact matching. The expected typo match appears for an eligible token. |
| A second snapshot and an interrupted import | Readers see a complete generation. Failed candidates stay private. Successful publication reflects removals and renamed credits. |
| A second snapshot introduces an artist MBID and a recording by a listed artist | Full mode automatically includes the new artist and their eligible catalog. Subset mode picks up the listed artist's recording and includes the new artist only if the allowlist or a selected credit calls for it. |
| A collaborator appears on a selected recording and has an unrelated recording | Subset mode resolves the collaborator's credit. Their unrelated recording stays outside the subset unless it independently qualifies. |
| Subset mode has a missing or empty allowlist | The worker rejects the configuration and the active catalog stays available. |
| Anonymous and signed-in clients | Both can search through the RPC. Attempts to access staging, inactive generations or ingestion writes fail. |

Store source snippets in `tests/fixtures/musicbrainz-relational/`, public request/response examples in `contracts/search/` and cross-component tests in `tests/integration/`. Keep a versioned list of queries with expected MBIDs, group membership and ordering expectations. Include ambiguous titles, empty results, length boundaries, and the default and maximum result limits.

## Performance decision

Measure elapsed time from client dispatch to receipt of the RPC response, including the network and excluding the 200 ms debounce. Replay the same mix of queries with **20 concurrent simulated users** against the representative catalog in two conditions: normal operation and an active import, including index construction and publication.

| Report for each run | Acceptance |
|---|---|
| Client location, dataset size, database tier, run duration, request rate, successful request count and error rate | Enough context to reproduce the result and spot failures hidden by latency statistics |
| p95 round-trip latency (95% of responses complete within this time) | **At or below 300 ms** in each condition, preferably **below 200 ms** |
| Expected global result order and response shape | Review regressions against the checked-in relevance cases |
| Peak disk, worker runtime and resource use | Use observations to estimate the cost of a larger catalog |

Run routine correctness tests on fixtures in CI. Run the load test from a stated client location against staging and capture import timing with the results. Rehearse and measure a full-mode import at production scale. Review relevance, latency and capacity together. If the targets are missed, inspect query plans, field weights and contention, then rerun the same workload before deciding whether to add a separate search engine.

Run `task search:benchmark -- --condition steady` against local Supabase or set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` for staging. The task defaults to the v1 RPC. Pass `--rpc-version v2` after `--` to measure v2. Warm up each revision, then alternate repeated runs with the same round count. The workload uses the default 15 results total. Compare error counts, request rates, overall p95 and per-query p95, including common prefixes, artist-and-title queries and typos.

For the import condition, run the snapshot worker concurrently and pass `--condition import`. This option labels the run. Adjust `--rounds` to cover index preparation and publication, and corroborate overlap with the worker timestamps. Record the dataset, region, tier, client location and revision with the output. Use the absolute 300 ms ceiling for the latency decision.
