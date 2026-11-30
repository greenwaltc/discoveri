# 1. Rank a title and its credited artist together

**Implementer:** GPT-6.2 Sol, Extra High. **Branch:** `dev-artist-title-ranking`. This guide introduces the v2 RPC and prepares the fields that guide 2 will reuse.

Start at the repository root. Read [AGENTS.md](../../AGENTS.md), the [handoff](../../project_context/STATUS.md), the [v1 contract](../../contracts/search/README.md) and the [shared implementation and release rules](../search.md#implementing-the-ranking-changes). Create the branch with `git switch -c dev-artist-title-ranking dev`. On resumption, switch to the existing branch, inspect the working tree and the latest checkpoint commit, and rerun that checkpoint's checks. **Commit the scoped changes and verification evidence after every completed checkpoint.**

## Checkpoint progress

Update this table in this guide as you work. Mark the current checkpoint **In progress** and record the last verified result and next action before pausing or when blocked. After its checks pass, mark it **Complete**, link the evidence, and include this guide in the same checkpoint commit. On resumption, start with the first unfinished row.

| Checkpoint | Status | Evidence and next action |
|---|---|---|
| 1. Pin the baseline and fixtures | Complete | [Parallel cases](../../contracts/search/examples/artist-title.yaml) pin v1 on `0f5b82d`. Contract validation and disposable v1 integration passed for all 10 cases. V2 expectations are checked for shape only here. |
| 2. Prepare reusable field data | Complete | [Revision 1](../../supabase/migrations/20261130000100_ranking_documents.sql) passed seed, worker replay, interrupted-range and rollback checks in `task relational:integration`. The disposable 68,749-entity sample used 17,973,248 bytes for rows and 14,966,784 bytes for indexes. |
| 3. Expose and verify v2 | Pending | |
| 4. Measure and hand off | Pending | |

## What a listener should see

- Both `Jeff Buckley Hallelujah` and `Hallelujah Jeff Buckley` should favor his recording among candidates in the same tier. `Radiohead Kid A` can favor both the song and the album. Either may win their remaining tie.
- A recording or Album/EP earns the boost when distinct, nonempty parts of the query match complete normalized terms in one title or title alias and one explicitly credited artist's spelling. Accept either field order and any credited collaborator. A word appearing in both fields cannot supply both pieces of evidence from one occurrence in the query. An artist entity receives no combined boost.
- Preserve literal search, accent normalization, and stronger tiers. A whole-name exact match for `Radiohead Kid A` still leads a combined full-text match. An unfinished word such as `Kid` for a hypothetical title `Kidder` can find ordinary prefix candidates but earns no complete-term credit. Only actual credited spellings participate in the artist half.

## Checkpoints

1. **Pin the baseline and fixtures.** Record the base commit, v1 ordered identities, and the v2 expected order in parallel contract examples. Cover reversed fields, a title alias, a second credited collaborator, repeated words, incomplete input, and a synthetic exact-name collision. Include more than 20 candidates with the desired hit late in MBID order and request limits 1, 15, and 20. Keep v1 expectations intact. Run `task contracts:search:check`; distinguish expected v2 cases from a passing RPC test in the checkpoint record. [Ranked fixture harness](../../tests/integration/check_ranked_cases.py)
2. **Prepare reusable field data.** In a forward migration, build generation- and revision-scoped fields from `catalog.entities` and ordered `catalog.artist_credits`. Preserve positions within the canonical title/name, each distinct alias, and each individual credited spelling. Guide 2 needs to distinguish a phrase in one alias from words split across two aliases. Use the shared normalizer and indexed candidate retrieval. Prove a collaborator is retrievable even when credit join text abuts their name. Track bounded build ranges in the database and checksum or count their output. Test interruption, replay, the seed/fixture builder, the weekly worker path and a retained generation. Record the subset build size and indexes. These inputs are already in PostgreSQL. [Relational preparation](../../supabase/migrations/20261129000200_relational_preparation.sql) · [Fixture builder](../../tests/integration/check_ranked_cases.py)
3. **Expose and verify v2.** Add `public.search_catalog_v2` alongside v1, with matching validation, grants, response fields and a generation-scoped private reader. Implement the combined score inside the matching tier before its limit. Deduplicate before limiting and hydrate only winners. Test both short-query paths, equality with v1 for those inputs, direct access denials and the documented legacy-generation fallback. Extend the disposable integration suite to call both versions as anonymous and signed-in clients. Give the benchmark a `--rpc-version v1|v2` option, defaulting to its current v1 endpoint, and include the selected version in reports. Run `task dev:check` and `task relational:integration`. [Current reader](../../supabase/migrations/20261129000700_release_group_artwork.sql) · [Benchmark driver](../../tests/performance/search_latency.py)
4. **Measure and hand off.** Compare v1 and this signal on the same representative subset. Record intended first hits, acceptable ties, query plans, p95, errors, peak disk and build time using the shared release rules. Include the prepared-field revision and how to inspect or resume a build. Guide 2 starts after these commits are integrated into `dev`. Flutter cutover and the combined full-catalog build belong to guide 3.
