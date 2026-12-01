# 0016. Rank the entire search list across entity types

**Accepted · 2026-11-27**

`search_catalog_v1` returns one ordered JSON list of recordings, Album/EP groups and artists. Default 15, limit 1–20 total, with any type able to fill the list. Match tiers are exact title/name/alias, entity prefix, exact/prefix artist credit, full text, then eligible single-token typo. Break ties by ascending MBID then type. Hydrate winners only. Flutter preserves their typed order.

The invoker wrapper validates input. A private fixed-query reader uses a dedicated read-only role and scopes indexed lookups to the resolved active generation. Deploy and verify SQL before the client. Require round-trip p95 ≤300 ms in steady search and during imports, preferably <200 ms.

[ADR 0035](0035-search-ranking-signals.md) retains these rules for v1 and introduces a parallel v2 with relevance signals within the tiers.

[0002](0002-supabase-search.md) · [0013](0013-search-clear-and-row-labels.md) · Contract (`contracts/search/README.md` at `23cbd88`) · [Benchmark procedure](../../project_plan/acceptance.md) · [0017](0017-search-candidate-work.md) · [0018](0018-initial-database-baseline.md)
