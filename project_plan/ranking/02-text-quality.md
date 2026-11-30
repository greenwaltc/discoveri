# 2. Rank phrases, proximity and typos within a text tier

**Implementer:** GPT-6.2 Sol, Extra High. **Branch:** `dev-text-tier-ranking`. Start from `dev` after [guide 1](01-artist-title.md) has landed. Reuse its v2 reader, field positions, fixtures and benchmark selector.

Read [AGENTS.md](../../AGENTS.md), the [handoff](../../project_context/STATUS.md), the [search standard](../../standards/components/search.md) and the [shared implementation and release rules](../search.md#implementing-the-ranking-changes). Run `git switch -c dev-text-tier-ranking dev` on first start. On resumption, switch to that branch, read the latest checkpoint and rerun its checks. **Commit the scoped changes and verification evidence after every completed checkpoint.**

## Checkpoint progress

Update this table in this guide as you work. Mark the current checkpoint **In progress** and record the last verified result and next action before pausing or when blocked. After its checks pass, mark it **Complete**, link the evidence, and include this guide in the same checkpoint commit. On resumption, start with the first unfinished row.

| Checkpoint | Status | Evidence and next action |
|---|---|---|
| 1. Define comparable pairs | Complete | [Nine parallel cases](../../contracts/search/examples/text-quality.yaml) passed schema validation and matched both guide 1 RPCs on disposable Supabase. The two typo matches scored 0.556 and 0.727 on their normalized titles. |
| 2. Score the eligible candidates | Complete | [Forward migration](../../supabase/migrations/20261130000300_text_quality_search.sql) passed both judged suites on the upgraded sample. The full-text and typo statements used the existing GIN indexes for selective and broad queries. |
| 3. Prove compatibility and rebuild scope | Complete | `task dev:check` and disposable `task relational:integration` passed, including all Guide 1 cases, v1 regressions, short queries, fallback, and the exact-tier early exit. A populated upgrade retained revision 1, its row counts, and the same ranking and prefix relation files. |
| 4. Measure the incremental gain | Pending | |

## What a listener should see

For `night signals`, a full-text hit titled *The Night Signals Sessions* should lead *The Night Sky Signals Sessions*, all other evidence equal. Both should lead a hit whose only evidence is *Night* in one alias and *Signals* in another. An exact title or exact alias still leads all three. For a misspelling, the closer eligible spelling should win even if it has a higher MBID.

## Checkpoints

1. **Define comparable pairs.** On the guide 1 build, record v2's baseline order. Extend only the v2 expectations with phrase, nearby and distant terms in the same field, reversed terms, words split over title/alias or two aliases, and two eligible typo matches of known relative similarity. Include punctuation, accents and non-Latin text. Assign the stronger candidate a higher MBID. Include a winner outside the old first 20 and a tie decided by MBID and type. Validate the contract fixtures. [Contract cases](../../contracts/search/examples/ranked.yaml) · [Acceptance plan](../acceptance.md)
2. **Score the eligible candidates.** In the full-text tier, preserve guide 1's artist/title evidence. For otherwise comparable results, prefer an intact phrase in a title/name or individual title alias, then closer terms in one field, then dispersed matches. Measure positions per field and take the best evidence per entity. A phrase cannot bridge an alias, a title, or a credit boundary. In the typo tier, keep the existing single-token gate, threshold and indexed word-similarity predicate. Order admitted candidates by the corresponding numeric word similarity, using the query as the short argument, then stable identity. Apply the order before each tier's limit. Inspect inner query plans and test with selective and common terms. [PostgreSQL text ranking](https://www.postgresql.org/docs/17/textsearch-controls.html) · [PostgreSQL trigram functions](https://www.postgresql.org/docs/17/pgtrgm.html)
3. **Prove compatibility and rebuild scope.** Run the guide 1 cases, the new judged cases and v1 regressions. Compare cached and uncached short-prefix results against v1, including Unicode normalization and literal wildcard characters. Verify global limits and that weaker tiers are skipped when stronger tiers fill the list. The typo score is computed at query time. Phrase scoring can use guide 1's stored positions. If measurements require a different stored representation or index, version it, verify private preparation and rollback, and record its cost for guide 3's combined build. The MusicBrainz archive and short-prefix winners supply no new inputs here. Run `task dev:check` and `task relational:integration`.
4. **Measure the incremental gain.** Compare guide 1 alone with guides 1+2 on identical data and queries. Record intended first results, regressions, calls that reach the typo tier, buffer/sort work, and p95 in steady state and during an import. Record the final prepared-field revision and the remaining full-catalog work. Integrate into `dev` before guide 3 starts. [Benchmark and release rules](../search.md#implementing-the-ranking-changes)
