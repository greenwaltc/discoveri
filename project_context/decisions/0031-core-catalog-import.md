# 0031. Use the core relational snapshot as the catalog source

**Accepted · November 29, 2026**

Use the signed weekly MusicBrainz core export for catalog bootstrap and refresh. The relational worker owns source verification, scratch projection, typed COPY receipts and resumable search preparation. One image and its Kubernetes overlays support the full and subset workflows. The seeded local Supabase project continues to support app and database development.

Retire the earlier importer, its deployment and its alternate load API. Apply the forward migration after retiring its writer. Keep published generations and their provenance eligible for search, rollback and expiry. Test the upgrade against a populated database and compare new imports to expected catalog fingerprints and ordered RPC responses.

This closes the evaluation in [ADR 0028](0028-relational-snapshot-prototype.md). It replaces the source and staging details in [ADR 0003](0003-musicbrainz-snapshot-imports.md) and [ADR 0019](0019-snapshot-cache-and-jobs.md), the scratch representation in [ADR 0026](0026-partitioned-recording-staging.md), and the load selection in [ADR 0027](0027-catalog-bulk-load.md). The weekly cadence, signed acquisition, atomic switch and retention rules carry forward. [Worker plan](../../project_plan/relational-snapshot-import.md) · [Load receipts](0030-relational-load-receipts.md) · [Deployment runbook](../../docs/runbooks/relational-catalog-refresh.md)
