# 0031. Use the core relational snapshot as the catalog source

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-29**

Use signed weekly core exports for bootstrap and refresh. One image and its Kubernetes overlays handle full/subset runs, verification, scratch projection, COPY receipts and resumable preparation. Keep seeded local Supabase for development. [ADR 0034](0034-local-catalog-destination.md) defines that project's role as the destination for local imports.

Retire the earlier publisher and alternate load API. Stop its writer before the forward migration. Preserve published generations and provenance for reads, rollback and expiry. Verify populated upgrades and new imports against fingerprints and ordered RPC responses.

Preserve weekly cadence, signed acquisition, atomic publication and retention. This closes ADR 0028 and supersedes the source/staging choices in 0003/0019, scratch representation in 0026 and load selection in 0027.

[ADR 0028](0028-relational-snapshot-prototype.md) · [ADR 0003](0003-musicbrainz-snapshot-imports.md) · [ADR 0019](0019-snapshot-cache-and-jobs.md) · [ADR 0026](0026-partitioned-recording-staging.md) · [ADR 0027](0027-catalog-bulk-load.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · [Load receipts](0030-relational-load-receipts.md) · Deployment runbook (`docs/runbooks/relational-catalog-refresh.md` at `23cbd88`)
