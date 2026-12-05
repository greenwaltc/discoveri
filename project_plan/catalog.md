# MusicBrainz catalog

The preserved local Supabase catalog is a source for building a representative Elasticsearch development and evaluation subset. Read a pinned generation and retain the MusicBrainz identities, aliases, ordered credits, release-group relationships, and available release context relevant to that subset. Join behavioral signals from ListenBrainz through MusicBrainz identifiers and record their source and coverage separately.

The `catalog` schema keeps the entities and their relationships, along with historical derived search data. The `ingestion` schema keeps provenance and receipts from past imports. Both schemas have restricted access. [Baseline and access](../supabase/README.md) · [Roadmap](elasticsearch-roadmap.md)

The local relational worker loads signed core dumps, prepares searchable data in a separate generation and switches the active pointer after validation. Run a disposable fixture rehearsal before evaluating a refresh on the development database. [Refresh runbook](../docs/runbooks/relational-catalog-refresh.md) · [Worker guide](../services/catalog-relational-worker/README.md)
