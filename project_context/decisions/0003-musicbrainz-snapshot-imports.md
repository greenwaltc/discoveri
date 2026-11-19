# 0003. Rebuild the catalog from weekly MusicBrainz snapshots

**Status** · Accepted  
**Recorded** · 2026-11-18

A weekly refresh meets the initial product's freshness needs. Use one containerized Python CLI for bootstrap and scheduled refreshes. Read a complete dated set of MusicBrainz JSON entity dumps, select the representative catalog subset, and bulk-load a private candidate. Run the production refresh on Sunday at 03:00 in `America/Denver`.

Use temporary worker storage for raw files. Keep source URLs, checksums, snapshot identity, subset and pipeline versions, and validation results. Release raw files after successful publication and reclaim failed-run scratch separately. This avoids paying for a standing mirror or archive. Exact replay depends on the original dated files staying available. Consider a short-lived cache if measured retry costs justify it.

[Importer plan](../../project_plan/snapshot-worker.md) · [Catalog publication decision](0004-catalog-generations.md)
