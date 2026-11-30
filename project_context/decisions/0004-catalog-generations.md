# 0004. Publish validated catalog generations atomically

**Accepted · 2026-11-18**

The database validates private candidates and atomically updates the active pointer and success record under a lock. Each RPC reads one generation. MBIDs remain stable across refreshes.

Retain displaced generations for 48 hours. Coordinate separate expiry with publication and rollback. Size for overlapping generations, indexes and scratch. Test interruption, stale publishers, rollback and expiry races on PostgreSQL.

[ADR 0027](0027-catalog-bulk-load.md) · [ADR 0029](0029-resumable-relational-preparation.md) · [Catalog plan](../../project_plan/catalog.md) · [Catalog standards](../../standards/components/catalog.md) · [Count validation decision](0010-snapshot-coverage-and-counts.md)
