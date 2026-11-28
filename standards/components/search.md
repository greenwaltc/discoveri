# Search SQL and public RPC

Use the checked-in request and response schemas and examples across SQL, Dart and integration tests. In v2 the single typed results array preserves global order. Exercise the global limit across types, including six or more consecutive songs. In v1, within each of `songs`, `albums` and `artists`, array position is rank. All three arrays are present on success, including an empty search. Each hit has a stable `mbid`, `display_name`, `subtype` and `artist_credit`. Artist hits carry a null credit. [Search contract](../../contracts/search/README.md)

| Input to `search_catalog_v1(query_text, per_type_limit = 5)` | Required behavior |
|---|---|
| Trimmed query shorter than two characters | Return three empty arrays |
| Trimmed query longer than 128 characters | Return a validation error |
| Limit omitted | Return at most five per group |
| Requested count outside 1–20 | Bound the count server-side and document the boundary examples |
| Empty match set or ambiguous title | Return ordered arrays, including any empty group |

Use the contract's null handling, Unicode whitespace set and scalar count in SQL and Dart. Run the shared Unicode and whitespace boundary examples against both implementations. Validate at the RPC even when the UI performs an early check. Treat search terms as literal user input when constructing prefix and text queries, including punctuation, wildcard characters and whitespace. Keep errors distinct from a successful empty response.

## Document preparation and retrieval

- The candidate builder accepts a generation ID and prepares searchable documents before publication. Derive normalized titles, names, aliases, joined credits and full-text fields once per import. Preserve display text separately. Keep normalization in one SQL definition shared with query preparation. Version a change that requires rebuilding stored documents and ensure rollback generations remain searchable.
- Filter candidates to the resolved generation and group throughout retrieval. Start with indexed normalized exact and prefix paths, including aliases. Use indexed full-text candidates for longer input across prepared fields. Add indexed `pg_trgm` candidates only for eligible tokens of at least four characters. Keep the short-prefix path independent of trigram scoring. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/current/pgtrgm.html)
- Deduplicate by group and MBID before applying the global v2 limit or the independent v1 group limits. Rank exact entity matches ahead of partial or fuzzy ones and end the ordering with a stable tiebreaker, such as MBID. Preserve that order explicitly when aggregating into JSON arrays.
- Verify the stored prefix and live paths produce identical ordered hits. Inspect nested statements to confirm that retrieval stops once a stronger tier fills the limit. For stored prefixes, explain the bounded lookup before display hydration.
- Review `EXPLAIN (ANALYZE, BUFFERS)` for representative read queries at realistic cardinality, including short and common prefixes, aliases and typos. Check row counts, filtering, buffer work and sort cost. A sequential scan on a tiny fixture says little about a production plan. Choose index types, weights and thresholds with the versioned relevance and latency runs. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

V2 validates inputs as the caller and uses a private read-only function for indexed retrieval. Verify the function owner and grants, constrain every lookup to the resolved generation, and test that client roles cannot see candidate rows. [Global search decision](../../project_context/decisions/0016-globally-ranked-search.md)

Keep v1 callable and semantically compatible for deployed mobile clients. For a breaking change introduce a separately named RPC and parallel schema/examples. Exercise both on the same migrated database. For a ranking change, show before/after expected MBIDs and the query cases affected. [Search plan](../../project_plan/search.md) · [Testing and benchmarks](../quality/testing.md)
