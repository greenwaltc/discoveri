# 0015. Establish the Elasticsearch development baseline

**Accepted · 2026-12-01**

Use the preserved MusicBrainz rows in local Supabase as the source for a representative search subset. Keep the active generation, table definitions and rows, indexes, and access grants under a single baseline migration.

Inject a mock through Flutter’s `SearchRepository` so search, selection, and entity navigation are available during development. The [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md) defines the later search service and testing milestones.

The Spotify prototype replaces the mock as the active Flutter repository. [Successor decision](0017-spotify-catalog-search.md)
