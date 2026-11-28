# 0016. Rank the entire search list across entity types

**Accepted · November 27, 2026**

A listener searching an artist's name should see the exact artist before recordings that merely credit them. PostgreSQL selects the best 15 entities by default across recordings, Album and EP release groups, and artists. A caller may request 1–20 total results. Any type can occupy every position.

Rank by strongest matching tier in this order: exact entity title, name or alias, entity prefix, artist-credit exact or prefix, full-text match, then eligible single-token typo. Break ties by ascending MBID and then type. Fetch display fields for the winners and preserve their order in one JSON array.

The public RPC validates inputs with invoker permissions. A private, fixed-query function runs as a dedicated read-only role, resolves the active generation and filters each index lookup to it. Query plans through the v1 security-barrier views applied prefix, full-text and trigram predicates after reading the projection. Keeping the generation filter inside the fixed query permits index use while clients retain access only to published hits.

Flutter calls `search_catalog_v2` and displays the typed rows in response order. Deploy and verify the database migration before releasing the client. Keep the grouped v1 RPC available for installed clients. This updates the grouped response and display decisions in [0002](0002-supabase-search.md) and [0013](0013-search-clear-and-row-labels.md).

Report the v1 baseline alongside v2. The latency release condition is v2 round-trip p95 at or below 300 ms, preferably below 200 ms, both during steady reads and during import. A slower result than v1 can ship within that ceiling. [Contract](../../contracts/search/README.md) · [Benchmark procedure](../../project_plan/acceptance.md)

[0017](0017-search-candidate-work.md) describes how the reader reduces candidate work while preserving this ordering.
