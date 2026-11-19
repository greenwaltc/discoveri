# Search SQL and public RPC

Keep request/response schema and examples in `contracts/search/`. Treat the contract as shared by SQL, Dart and integration tests. Within each of `songs`, `albums` and `artists`, array position is rank. All three arrays are present on success, including an empty search. Each hit has a stable `mbid`, `display_name`, `subtype` and the artist credit where applicable. Specify the representation of inapplicable credit in the schema and examples.

| Input to `search_catalog_v1(query_text, per_type_limit = 5)` | Required behavior |
|---|---|
| Trimmed query shorter than two characters | Return three empty arrays |
| Trimmed query longer than 128 characters | Return a validation error |
| Limit omitted | Return at most five per group |
| Requested count outside 1–20 | Bound the count server-side and document the boundary examples |
| Empty match set or ambiguous title | Return ordered arrays, including any empty group |

Define null handling and the unit of character length in the contract. Use shared boundary examples including Unicode and surrounding whitespace so Dart and PostgreSQL agree. Validate at the RPC even when the UI performs an early check. Treat search terms as literal user input when constructing prefix and text queries, including punctuation, wildcard characters and whitespace. Keep errors distinct from a successful empty response.

## Document preparation and retrieval

- The candidate builder accepts a generation ID and prepares searchable documents before publication. Derive normalized titles, names, aliases, joined credits and full-text fields once per import. Preserve display text separately. Keep normalization in one SQL definition shared with query preparation. Version a change that requires rebuilding stored documents and ensure rollback generations remain searchable.
- Filter candidates to the resolved generation and group throughout retrieval. Start with indexed normalized exact and prefix paths, including aliases. Use indexed full-text candidates for longer input across prepared fields. Add indexed `pg_trgm` candidates only for eligible tokens of at least four characters. Keep the short-prefix path independent of trigram scoring. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/current/pgtrgm.html)
- Deduplicate by group and MBID before applying each group's limit. Rank exact entity matches ahead of partial or fuzzy ones and end the ordering with a stable tiebreaker, such as MBID. Preserve that order explicitly when aggregating into JSON arrays.
- Review `EXPLAIN (ANALYZE, BUFFERS)` for representative read queries at realistic cardinality, including short and common prefixes, aliases and typos. Check row counts, filtering, buffer work and sort cost. A sequential scan on a tiny fixture says little about a production plan. Choose index types, weights and thresholds with the versioned relevance and latency runs. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

Keep v1 callable and semantically compatible for deployed mobile clients. For a breaking change introduce a separately named RPC and parallel schema/examples. Exercise both on the same migrated database. For a ranking change, show before/after expected MBIDs and the query cases affected. [Search plan](../../project_plan/search.md) · [Testing and benchmarks](../quality/testing.md)
