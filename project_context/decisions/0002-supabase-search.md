# 0002. Serve search through a versioned Supabase RPC

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-18**

Flutter calls a versioned read-only Supabase Data API function. PostgreSQL searches active-generation documents using indexed exact/prefix, full-text and `pg_trgm` matching. Protect candidate data and ingestion, and preserve the public response contract.

One database lowers deployment and synchronization costs while sharing resources with imports. Benchmark relevance and concurrent latency on the representative subset during imports. Consider Typesense if measurements justify it, or Go for requirements such as per-user quotas or private aggregation.

Search contract (`contracts/search/README.md` at `23cbd88`) · [YAML source format](0008-yaml-search-contract.md) · [Search plan](../../project_plan/search.md) · [Benchmark criteria](../../project_plan/acceptance.md) · [0016](0016-globally-ranked-search.md) · [0018](0018-initial-database-baseline.md)
