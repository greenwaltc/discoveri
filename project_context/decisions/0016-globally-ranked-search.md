# 0016. Rank the entire search list across entity types

**Accepted · November 27, 2026**

A listener searching an artist's name should see the exact artist before recordings that merely credit them. PostgreSQL selects the best 15 entities by default across recordings, Album and EP release groups, and artists. A caller may request 1–20 total results. Any type can occupy every position.

Rank by strongest matching tier in this order: exact entity title, name or alias, entity prefix, artist-credit exact or prefix, full-text match, then eligible single-token typo. Break ties by ascending MBID and then type. Fetch display fields for the winners and preserve their order in one JSON array.

The public RPC validates inputs with invoker permissions. A private, fixed-query function runs as a dedicated read-only role, resolves the active generation and filters each index lookup to it. Keeping the generation filter inside the fixed query permits index use while clients retain access only to published hits.

Flutter calls `search_catalog_v1` and displays the typed rows in response order. Deploy and verify the database before releasing the client. This extends the search interface and display decisions in [0002](0002-supabase-search.md) and [0013](0013-search-clear-and-row-labels.md).

The latency release condition is round-trip p95 at or below 300 ms, preferably below 200 ms, during steady reads and imports. [Contract](../../contracts/search/README.md) · [Benchmark procedure](../../project_plan/acceptance.md)

[0017](0017-search-candidate-work.md) describes how the reader reduces candidate work. [0018](0018-initial-database-baseline.md) records the fresh database baseline and endpoint.
