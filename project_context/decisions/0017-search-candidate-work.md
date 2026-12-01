# 0017. Stop at the search limit and prepare common short prefixes

**Accepted · 2026-11-27**

Fill slots tier by tier, excluding prior winners and deduplicating by (type, MBID) before each limit. Hydrate winners together from the generation selected at request start.

Materialize up to 20 ordered identities for normalized two- or three-scalar prefixes with >20 matching key rows, counting aliases. Keep all winners if fewer than 20 distinct identities qualify. Use cached winners only when trimmed and normalized input both have two or three scalars. Misses use live tiers.

Publish prefix rows with documents. Cascade on rebuild and expiry, retain them for rollback, and grant the private reader SELECT. Writes go through catalog procedures.

[Global ranking decision](0016-globally-ranked-search.md) · [Generation lifecycle](0004-catalog-generations.md) · [Benchmark results](../../tests/performance/2026-11-27-search-candidates.md)
