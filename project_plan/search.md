# Search and RPC

**Owns** preparing searchable documents, indexing, ranking and the public response contract. Version SQL in `supabase/migrations/` and store schemas and examples as YAML in `contracts/search/`. This component can be developed on a seeded local database.

## Public contract

Flutter calls `search_catalog_v2(query_text, result_limit = 15)` through Supabase RPC. The function returns one JSON object with one globally ordered results array. Use the checked-in schemas and cases for field definitions, input bounds and expected results. Test the same boundaries by calling the RPC directly. Deploy v2 before distributing the updated client. Keep the grouped v1 RPC available to existing clients. [Search contract](../contracts/search/README.md)

## Preparing and ranking matches

Build documents for a specified [catalog generation](catalog.md) before it becomes active. Store the display values alongside normalized titles or names, artist credits and aliases. Give each document its generation, group, subtype and MBID. Joined credits and aliases are prepared once per import. Preserve the original spelling and accents for display.

| Input or match | Retrieval and ranking behavior |
|---|---|
| Exact normalized title, name or alias | Use an indexed lookup and give exact entity matches first priority across all types. |
| Short input, such as `ra` | Read stored winners for selected two- and three-scalar prefixes. Use live exact and prefix matching on a miss. |
| Longer input, such as an artist plus part of a title | Combine prefix candidates with indexed PostgreSQL full-text search across prepared fields. |
| Misspelled token of at least four characters | Include indexed `pg_trgm` similarity candidates. Exact matches outrank partial and fuzzy matches. |

Choose the best tier per entity, order by tier, MBID and type, then apply one global limit. The contract defines entity-prefix, credit, full-text and fuzzy precedence. Resolve the active generation once per request. Configure an exposed, read-only RPC with explicit execution grants for anonymous and signed-in callers. The v2 invoker RPC delegates retrieval to a fixed query owned by a read-only role. Each lookup is restricted to the active generation. Keep staging, candidate generations, worker procedures and private user data inaccessible to client roles, including through direct Data API requests.

Run tiers separately so weaker tiers can be skipped once the limit fills. Deduplicate identities within each tier and exclude previously selected identities before limiting. Store the top 20 for each short prefix with more than 20 matching normalized key rows. Only use stored results when both the trimmed and normalized text have two or three scalars. [Candidate decision](../project_context/decisions/0017-search-candidate-work.md)

**Ready when** the contract examples pass as a public caller, the short-input path avoids fuzzy scans, and representative queries meet the [acceptance targets](acceptance.md). Review actual query plans and tune field weights, index types and thresholds against the same benchmark corpus.

**When to revisit.** If measured quality or throughput warrants Typesense, build its own documents and indexes from the published Supabase catalog. Flutter can use a restricted search key behind its repository interface. A Go API becomes useful when there is a concrete need for shared caching, per-user quotas, private-data aggregation or a backend abstraction.

Reference: [PostgreSQL trigram matching and indexes](https://www.postgresql.org/docs/current/pgtrgm.html).
