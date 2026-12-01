# 0039. Rank exact artists and canonical albums in search

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-30**

Prepared v2 search gives an exact artist name priority over songs and releases with the same title. Match with or without the leading English article and use bounded counts of credited album entries to distinguish same-name artists. For an exact full-length album title, use official release status and the number of editions represented in the recording artwork index as evidence of prominence. A clearly dominant exact album can take the whole result list. Title plus artist still finds less prominent works with that title.

Group media hits by normalized canonical title, subtype, ordered credited artist MBIDs and recording version flags. Keep the strongest matching representative before taking each tier's winners. A match without credited identities keeps its own MBID. The grouping reduces repeated search rows while retaining the stored entities, and works by the same artist with identical titles and version flags can share a row. Edition coverage reflects the MusicBrainz snapshot and the worker's artwork choices. Listener popularity and definitive recording equivalence require different evidence.

Add a final-word prefix tier after complete full-text matches. Use the existing position-aware name and credit fields and indexed candidate terms. Keep the v1, short-prefix and unprepared-generation paths. Add a partial index for entity names and aliases so artist-credit collisions stay out of those lookups. Index existing edition and discography evidence without rebuilding ranking documents. Measure full-catalog latency before hosted rollout.

Search contract (`contracts/search/README.md` at `23cbd88`) · Ranking migration (`supabase/migrations/20261130000700_search_discovery.sql` at `23cbd88`) · [Predecessor](0035-search-ranking-signals.md)
