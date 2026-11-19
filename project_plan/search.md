# Search and RPC

**Owns** preparing searchable documents, indexing, ranking and the public response contract. Version SQL in `supabase/migrations/` and publish schema and example responses in `contracts/search/`. This component can be developed on a seeded local database.

## Public contract

Flutter calls `search_catalog_v1(query_text, per_type_limit = 5)` through Supabase RPC. The function returns a single JSON object with three arrays, including empty ones. Within each array, position is rank. Each hit includes a stable MBID, display name, subtype and artist credit where applicable. The enclosing array identifies the entity kind.

```json
{
  "songs": [],
  "albums": [{
    "mbid": "11111111-1111-4111-8111-111111111111",
    "display_name": "Night Signals",
    "subtype": "EP",
    "artist_credit": "Example Ensemble"
  }],
  "artists": []
}
```

The example is synthetic. A server-side limit applies independently to each group. Trim the query, return empty groups for fewer than two characters, reject input longer than 128 characters and bound the requested count to 1–20. Test those boundaries by calling the RPC directly. Preserve v1 for deployed mobile clients if a future response format needs v2.

## Preparing and ranking matches

Build documents for a specified [catalog generation](catalog.md) before it becomes active. Store the display values alongside normalized titles or names, artist credits and aliases. Give each document its generation, group, subtype and MBID. Joined credits and aliases are prepared once per import. Preserve the original spelling and accents for display.

| Input or match | Retrieval and ranking behavior |
|---|---|
| Exact normalized title, name or alias | Use an indexed lookup and give exact entity matches first priority within a group. |
| Short input, such as `ra` | Use indexed exact and prefix matching. |
| Longer input, such as an artist plus part of a title | Combine prefix candidates with indexed PostgreSQL full-text search across prepared fields. |
| Misspelled token of at least four characters | Include indexed `pg_trgm` similarity candidates. Exact matches outrank partial and fuzzy matches. |

Use a stable tiebreaker such as MBID for otherwise equal ranks. Resolve the active generation once per request. Configure an exposed, read-only RPC with explicit execution grants for anonymous and signed-in callers. Prefer invoker permissions with read access limited to the published search projection. Keep staging, candidate generations, worker procedures and private user data inaccessible to client roles, including through direct Data API requests.

**Ready when** the contract examples pass as a public caller, the short-input path avoids fuzzy scans, and representative queries meet the [acceptance targets](acceptance.md). Review actual query plans and tune field weights, index types and thresholds against the same benchmark corpus.

**When to revisit.** If measured quality or throughput warrants Typesense, build its own documents and indexes from the published Supabase catalog. Flutter can use a restricted search key behind its repository interface. A Go API becomes useful when there is a concrete need for shared caching, per-user quotas, private-data aggregation or a backend abstraction.

Reference: [PostgreSQL trigram matching and indexes](https://www.postgresql.org/docs/current/pgtrgm.html).
