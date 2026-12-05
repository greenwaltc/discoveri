# Search

Flutter sends trimmed queries to Supabase `search_catalog_v2`. Keep RPC order. The reader ranks evidence from the MusicBrainz catalog, resolves recordings by the active canonical revision and returns up to 15 distinct entities. [Search contract](../contracts/search/README.md) · [Client setup](../apps/client/README.md)

The deferred Elasticsearch path covers catalog shaping, retrieval, ranking, Flutter integration and full-catalog qualification. [Elasticsearch roadmap](elasticsearch-roadmap.md)

## Reference search fixture

The retired research fixture stores sourced release programs, aliases, query families, splits and Spotify/Apple Music observations. At revision `263bcec`, the fixture is `scripts/data/search-surface.json` and its collector is `scripts/data/collect_spotify_search.py`. Stream the fixture from Git into a local parser to extract relevant cases. Preserve family splits and report catalog gaps separately from relevance misses.

```sh
git show 263bcec:project_plan/search.md
```

### Collect Spotify Web API results

See the historical plan above for the collector command, credential path, pacing and checkpoint format.

### Capture reference results

Historical plan defines storefront, phase, account context, section order, displayed ranks, blocked observations and merge rules. For current qualification use the [frozen MusicBrainz judgments](../tests/performance/musicbrainz-search-relevance.md).
