# 0020. Serve canonical MusicBrainz search through Supabase

**Accepted · 2026-12-04**

Flutter searches the versioned PostgreSQL MusicBrainz catalog. The provider returns one ranked list of typed MBIDs. Flutter preserves that order and uses the MBID for selection, MusicBrainz navigation, and the catalog facts displayed in the recommendation seed.

Keep core entities, credits and source search evidence under the core generation. Audit each separately pinned canonical dump before selecting its revision. Match a submitted query against the source versions, resolve each matching recording to its canonical recording when one exists, and group by resolved identity before taking the result limit. Use the representative's display facts and destination. Keep distinct unmapped recordings and distinct same-title artists and release groups searchable.

Build Flutter with the destination project URL and public Supabase key. Launch and build tasks take these values from the environment first, with local configuration files as a development fallback. Recover retired Spotify research inputs from Git when needed. [Research archive](../../project_plan/search.md#reference-search-fixture) Historical PostgreSQL readers serve existing catalog generations until a validated revision is selected.

Supersedes [0017](0017-spotify-catalog-search.md) for the active search source. [Search interface](../../contracts/search/README.md) · [Publication runbook](../../docs/runbooks/relational-catalog-refresh.md)
