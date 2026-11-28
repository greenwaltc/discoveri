# 0017. Stop at the search limit and prepare common short prefixes

**Accepted · November 27, 2026**

The v2 reader fills the requested result count in rank order. Each tier excludes identities already selected and deduplicates by type and MBID before taking the remaining slots. Later tiers run only while slots remain. One query fetches display fields for the ordered winners in the generation selected at the start of the request.

Catalog preparation stores up to 20 ordered identities for each normalized two- or three-scalar prefix with more than 20 matching key rows. Counting keys includes the cost of repeated aliases. Even a selected prefix with fewer than 20 distinct identities stores its complete result set. A lookup uses those rows when both the trimmed and normalized queries have two or three scalars. A miss uses the live tier queries, including on generations built before this migration.

Prefix rows are prepared and published with their documents. Foreign keys cascade on document rebuild and generation expiry, so retained generations can serve the same prefix after rollback. The reader has SELECT access to the private relation. Catalog preparation keeps its existing procedure-only write boundary.

[Global ranking decision](0016-globally-ranked-search.md) · [Generation lifecycle](0004-catalog-generations.md) · [Benchmark results](../../tests/performance/2026-11-27-search-candidates.md)
