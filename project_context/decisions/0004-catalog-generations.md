# 0004. Publish validated catalog generations atomically

**Status** · Accepted  
**Recorded** · 2026-11-18

An import can fail partway through, and each search needs a coherent set of results. Build and validate a private candidate generation. The catalog database owns publication and atomically switches the active pointer and records success under a lock. Each RPC reads all groups from one generation. Stable MusicBrainz IDs identify entities across refreshes.

Retain the displaced generation for 48 hours for rollback. Expire inactive generations separately from import and coordinate cleanup with publication and rollback. Budget for concurrent generations, search indexes, and staging during a refresh. Test interrupted imports, stale publishers, rollback, and expiry races against real PostgreSQL.

[ADR 0027](0027-catalog-bulk-load.md) sets the default database batch size and adds session-local typed COPY for imports.

[ADR 0029](0029-resumable-relational-preparation.md) adds durable checkpoints to relational preparation.

[Catalog plan](../../project_plan/catalog.md) · [Catalog standards](../../standards/components/catalog.md) · [Count validation decision](0010-snapshot-coverage-and-counts.md)
