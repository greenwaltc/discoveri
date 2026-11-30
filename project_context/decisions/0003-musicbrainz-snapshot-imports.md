# 0003. Rebuild the catalog from weekly MusicBrainz snapshots

**Status** · Accepted  
**Recorded** · 2026-11-18

A weekly refresh meets the initial product's freshness needs. Use one containerized Python CLI for bootstrap and scheduled refreshes. Read a complete dated MusicBrainz snapshot, select the eligible catalog, and bulk-load a private candidate. Run the production refresh on Sunday at 03:00 in `America/Denver`.

ADR 0009 updates the selection policy. Subset mode serves development and testing. Production uses full mode so newly introduced artist MBIDs are eligible automatically. [Import scope decision](0009-catalog-import-scope.md)

Use temporary worker storage for raw files. Keep source URLs, checksums, snapshot identity, subset and pipeline versions, and validation results. Release raw files after successful publication and reclaim failed-run scratch separately. This avoids paying for a standing mirror or archive. Exact replay depends on the original dated files staying available. Consider a short-lived cache if measured retry costs justify it.

[Importer plan](../../project_plan/relational-snapshot-import.md) · [Catalog publication decision](0004-catalog-generations.md) · [Recording archive coverage](0010-snapshot-coverage-and-counts.md)

[ADR 0019](0019-snapshot-cache-and-jobs.md) adds a reusable local cache and an explicit full-mode development Job.

[ADR 0028](0028-relational-snapshot-prototype.md) extends the weekly rebuild design with an independent core relational import prototype.

[ADR 0031](0031-core-catalog-import.md) records the surviving core-snapshot workflow and the superseded implementation choices.
