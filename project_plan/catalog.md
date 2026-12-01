# MusicBrainz catalog

The preserved local Supabase catalog is a source for building a representative Elasticsearch development and evaluation subset. Read a pinned generation and retain the MusicBrainz identities, aliases, ordered credits, release-group relationships, and available release context relevant to that subset. Join behavioral signals from ListenBrainz through MusicBrainz identifiers and record their source and coverage separately.

The `catalog` schema keeps the entities and their relationships, along with historical derived search data. The `ingestion` schema keeps provenance and receipts from past imports. Both schemas have restricted access. [Baseline and access](../supabase/README.md) · [Roadmap](elasticsearch-roadmap.md)
