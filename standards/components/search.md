# Search SQL and public RPC

Use the checked-in request and response schemas and examples across SQL, Dart and integration tests. Array position in `results` gives the global rank. Exercise the limit across entity types, including six or more consecutive songs. Each hit carries its `type`, `mbid`, `display_name`, `subtype` and `artist_credit`. Artist hits carry a null credit. [Search contract](../../contracts/search/README.md)

| Input to `search_catalog_v1(query_text, result_limit = 15)` | Required behavior |
|---|---|
| Trimmed query shorter than two scalars or no matches | Return an empty `results` array |
| Trimmed query longer than 128 scalars | Return a validation error |
| Limit omitted | Return at most 15 results total |
| Requested count outside 1–20 | Clamp the count server-side |

Use the contract's null handling, Unicode whitespace set and scalar count in SQL and Dart. Run the shared Unicode and whitespace boundary examples against both implementations. Validate at the RPC even when the UI performs an early check. Treat search terms as literal user input when constructing prefix and text queries, including punctuation, wildcard characters and whitespace. Keep errors distinct from a successful empty response.

## Document preparation and retrieval

- The candidate builder accepts a generation ID and prepares searchable documents before publication. Derive normalized titles, names, aliases, joined credits and full-text fields once per import. Preserve display text separately. Keep normalization in one SQL definition shared with query preparation. Version a change that requires rebuilding stored documents and ensure rollback generations remain searchable.
- Filter candidates to the resolved generation and group throughout retrieval. Start with indexed normalized exact and prefix paths, including aliases. Use indexed full-text candidates for longer input across prepared fields. Add indexed `pg_trgm` candidates only for eligible tokens of at least four characters. Keep the short-prefix path independent of trigram scoring. [PostgreSQL trigram indexes](https://www.postgresql.org/docs/current/pgtrgm.html)
- Deduplicate by group and MBID before applying the global limit. Rank exact entity matches ahead of partial or fuzzy ones and end the ordering with a stable tiebreaker, such as MBID. Preserve that order explicitly when aggregating into JSON arrays.
- Verify the stored prefix and live paths produce identical ordered hits. Inspect nested statements to confirm that retrieval stops once a stronger tier fills the limit. For stored prefixes, explain the bounded lookup before display hydration.
- Review `EXPLAIN (ANALYZE, BUFFERS)` for representative read queries at realistic cardinality, including short and common prefixes, aliases and typos. Check row counts, filtering, buffer work and sort cost. A sequential scan on a tiny fixture says little about a production plan. Choose index types, weights and thresholds with the versioned relevance and latency runs. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

The RPC validates inputs as the caller and uses a private read-only function for indexed retrieval. Verify the function owner and grants, constrain every lookup to the resolved generation, and test that client roles cannot see candidate rows. [Global search decision](../../project_context/decisions/0016-globally-ranked-search.md)

Once clients are deployed, keep their search contract callable and semantically compatible. A future breaking change needs a separately named function, parallel schema and examples. For a ranking change, show before/after expected MBIDs and the query cases affected. [Search plan](../../project_plan/search.md) · [Testing and benchmarks](../quality/testing.md)

For v2, apply ranking signals and media grouping before truncating a tier. Test an intended winner outside v1's first 20, exact artist and album collisions, and a partial artist spelling combined with a title. Compare cached and live short-query ordering with v1. Publish prepared ranking fields as a complete, versioned set and verify that older retained generations remain searchable. [Ranking decision](../../project_context/decisions/0035-search-ranking-signals.md) · [Canonical results decision](../../project_context/decisions/0039-search-canonical-results.md)

Score full-text phrase and proximity within one prepared title, name, or alias at a time. Count repeated query terms at distinct positions. Keep the indexed typo eligibility predicate and sort its candidates by word similarity with the query as the first argument. [Text-quality cases](../../contracts/search/examples/text-quality.yaml)
