# Search

Flutter uses the Spotify Search endpoint after explicit query submission. The adapter normalizes up to ten results per kind, and the proxy returns up to 15 after mixed text ranking. Use local development app credentials to enable the direct calls. [Implementation guide](spotify-search-implementation.md) · [Client setup](../apps/client/README.md)

The deferred Elasticsearch path covers catalog shaping, retrieval, ranking, Flutter integration and full-catalog qualification. [Elasticsearch roadmap](elasticsearch-roadmap.md)

## Reference search fixture

The [search surface](../scripts/data/search-surface.json) is a UTF-8 JSON file with an artist roster, release and recording inventories, and an ordered query queue. The [Supabase seed](../supabase/seed.sql) contributes Depeche Mode, Knocked Loose, Portishead, Olivia Rodrigo, and Justice. The researched additions are Djo, Hachikome, Béton Armé, The Last Dinner Party, Sour Widows, Adele, Beyoncé, and Bad Bunny. The roster ranges from global pop and Latin stars through established electronic and charting indie acts to smaller independent catalogs. Queries include stage names, Japanese titles and transliterations, diacritics, numbers, symbols, guest credits, and recent releases. The artist and release records link to the artist, label, or storefront sources used to establish the discographies and tracklists.

Core releases cover studio albums and original EPs, including full split EPs. Use one sourced program per release. Exclude standalone and extended singles, live albums, compilations, and duplicate reissues. Djo’s standalone *The Crux Deluxe* and Olivia Rodrigo’s four-track *GUTS: the secret tracks* each document a separately released program. Every named recording in each selected program has a row, including named passages that can be embedded in adjacent tracks on streaming editions. A recording’s `position` is its order in the fixture’s source program. Local IDs identify fixture rows and can later be mapped to MusicBrainz.

Preserve the original display name or title. Put common US keyboard spellings in `aliases`, such as `Beyonce` for `Beyoncé`, and keep published romanizations for alternate scripts. Use a specific alias when a symbol stands for a letter. The artist-only `P!nk` case pairs the exact spelling with `Pink`. Give each alias a submitted query in the same family and split as the original. Reuse a query when the same term already covers that entity.

### Collect Spotify Web API results

Run the collector from the repository root. It reads `client_id` and `client_secret` from the credentials directory. The script defaults to `.local/spotify_apps/discovery_dev`. The local directory used for this fixture is `.local/spotify_apps/discoveri_dev`.

```sh
python3 scripts/data/collect_spotify_search.py --credentials-dir .local/spotify_apps/discoveri_dev
```

The collector uses client credentials and sends the literal query with `type=album,artist,track` and the fixture's market. It requests one page at offset zero with up to five results per type. Each response contains three separately ordered arrays. Positions are ranks within their returned type. Use the Spotify UI capture below to observe a mixed list or Top Result. Both fixture phases use the same API endpoint, with prefixes sent as literal query text. [Spotify Search](https://developer.spotify.com/documentation/web-api/reference/search) · [Client credentials](https://developer.spotify.com/documentation/web-api/tutorials/client-credentials-flow)

The collector checkpoints the request parameters, timestamp, HTTP status, and ranked result summaries under `observations.spotify_web_api`. Run the same command again to resume pending entries. Use `--max-queries 1` for a smoke test. It spaces requests at least one second apart, follows `Retry-After` for throttling, and stops when Spotify reports an exhausted quota. [Rate limits](https://developer.spotify.com/documentation/web-api/concepts/rate-limits) · [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)

### Capture reference results

1. Walk `queries` in file order. Start with the `first_pass` entries, then continue through `catalog`. Use the literal `text`, including punctuation and script. Read `entity_ids` as context for the search intent and let the platform searches surface other candidates. If `requested_version` is present, evaluate the version explicitly.
2. Run the query on Spotify and Apple Music separately, using the US English catalog surface and the least personalized access available. For `as_you_type`, capture the results before submission. For `submitted`, capture the submitted search page. Record the actual surface and account context.
3. Each UI observation starts at `null`. Save it under `observations.spotify` or `observations.apple_music` and continue from the next pending platform. Preserve the query and entity IDs so independent passes can merge their observations. Keep variants of a query in its existing `family_id` and `split`. Use only `tuning` families for tuning.

An observed value has `status: "observed"`, `observed_at` (UTC), `storefront`, `locale`, `account_context`, `surface`, and `sections`. Save sections in display order with their visible `label` and ordered `results`. For each artist, album, EP or song, save its displayed `rank` within the section, `type`, `title`, `artist_credit` when shown, and the entity `url` when available. Capture up to the first five rows per section and include Top Result if shown. Keep a result if it appears in more than one section. Use an empty `sections` array when the platform shows no results. If the requested surface is inaccessible, record `status: "blocked"`, the attempted context, and a brief `reason` so it can be retried later.

When both platform passes are ready, use the observations to judge relevance, allowing for more than one valid answer and recording catalog gaps. The fixture currently contains the collection queue and catalog context. The relevance judgments still need to be made.
