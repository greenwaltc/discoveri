# 0003. Rebuild the catalog from weekly MusicBrainz snapshots

**Accepted · 2026-11-18**

Bootstrap and refresh private candidates from complete dated snapshots with one Python container. Run production full refreshes Sundays at 03:00 `America/Denver`. Use subsets in development.

Record source URLs, checksums, snapshot ID, scope, pipeline and validation. Use temporary storage to avoid a standing archive. Reclaim raw files after publication and failed-run scratch separately. Exact replay needs the original files. Revisit hosted caching when retry costs warrant it.

[Import scope decision](0009-catalog-import-scope.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · [Catalog publication decision](0004-catalog-generations.md) · [Recording archive coverage](0010-snapshot-coverage-and-counts.md) · [ADR 0019](0019-snapshot-cache-and-jobs.md) · [ADR 0028](0028-relational-snapshot-prototype.md) · [ADR 0031](0031-core-catalog-import.md)
