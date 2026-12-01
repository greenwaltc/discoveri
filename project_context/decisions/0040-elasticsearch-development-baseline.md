# 0040. Establish the Elasticsearch development baseline

**Accepted · 2026-12-01**

Use the preserved MusicBrainz rows in local Supabase as the source for a representative search subset. Keep the active generation, table definitions and rows, indexes, and access grants. Consolidate the schema into a single migration and retire the PostgreSQL search and relational ingestion routines.

Inject a mock through Flutter’s `SearchRepository` so search, selection, and entity navigation are available during development. The [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md) defines the later search service and testing milestones.

Supersedes the earlier [Supabase search](0002-supabase-search.md), [core relational import](0031-core-catalog-import.md), [local catalog destination](0034-local-catalog-destination.md), [client backend profiles](0036-client-build-profiles.md), [database baseline](0018-initial-database-baseline.md), and [canonical SQL ranking](0039-search-canonical-results.md) decisions as current implementation guidance.
