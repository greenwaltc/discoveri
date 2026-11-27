# 0002. Serve search through a versioned Supabase RPC

**Status** · Accepted  
**Recorded** · 2026-11-18

Catalog storage and the first search implementation can share one database. Flutter calls `search_catalog_v1` over the Supabase Data API. PostgreSQL ranks prepared search documents from the published generation using indexed exact and prefix matching, full-text search, and `pg_trgm`. Grant public callers the read-only search surface and keep candidate data and worker operations private. Treat the three ordered result groups and the versioned response shape as a public contract for installed clients.

This keeps deployment and synchronization costs low, while search shares database resources with imports. Benchmark relevance and concurrent latency on the representative subset, including during imports. Consider a separate index such as Typesense if those measurements warrant it. A Go service is an option when requirements such as per-user quotas or private aggregation justify a service boundary.

[Search contract](../../contracts/search/README.md) · [YAML source format](0008-yaml-search-contract.md) · [Search plan](../../project_plan/search.md) · [Benchmark criteria](../../project_plan/acceptance.md)

The current client uses the globally ranked v2 response described in [0016](0016-globally-ranked-search.md).
