# 0035. Introduce relevance signals in a parallel v2 search RPC

**Accepted · 2026-11-30 · Implementation planned**

V1 promises MBID ordering within each match tier. Changing which candidates survive its limit would affect existing callers. Introduce `search_catalog_v2` with the same arguments, identities, result fields and global limits. Retain v1. Preserve exact-match and tier priority, the short-query cache and live order, deduplication, and the final MBID/type tie-breaker. For longer input, score within each tier before taking its winners. [V1 decision](0016-globally-ranked-search.md) · [Short-prefix decision](0017-search-candidate-work.md) · [Initial database baseline](0018-initial-database-baseline.md)

Use disjoint title and credited-artist terms, then phrase, proximity and typo quality within eligible tiers. Give recordings on official editions and Album/EP groups containing an official edition one small boost each. Explicit live/remix intent takes precedence over that boost. Preserve qualifier words from canonical recording titles in both Flutter views. A future ListenBrainz signal could break close ties using capped, type-normalized unique-listener counts. Its ETL awaits a source and feasibility decision.

Prepare the text features from existing PostgreSQL catalog rows. Backfill official status for the current local catalog from its exact verified MusicBrainz archive during guide 3 and include the same derivation in subsequent weekly imports. Keep partially built data private, activate validated ranking data atomically, and preserve searchable rollback generations. Evaluate signals independently before a combined full-catalog build. [Implementation guides and acceptance](../../project_plan/search.md#implementing-the-ranking-changes) · [Catalog publication](0004-catalog-generations.md)

[Automatic activation for explicit backfills](0038-activate-release-context-backfills.md) defines when the backfill selects the completed ranking data.

[Canonical search results](0039-search-canonical-results.md) updates longer v2 queries with exact artist intent, dominant album matches, media grouping and final-word completion.
