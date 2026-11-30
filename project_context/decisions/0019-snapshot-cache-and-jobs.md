# 0019. Cache one MusicBrainz snapshot locally and use job-owned scratch on GKE

**Accepted · November 27, 2026**

Use the existing worker image and database publication ledger for manual and weekly Kubernetes Jobs. Pin one dated manifest, verify the MusicBrainz signature on remote downloads and check the archive digests. A published logical input returns before any archive access, including after rollback. The restricted maintenance login runs generation expiry independently.

This updates [0003](0003-musicbrainz-snapshot-imports.md) for developer machines. Keep a reusable, Git-ignored cache on the host, accessible to kind through Colima. Refresh cache files atomically and rotate old managed data after the replacement has been verified. Production keeps compressed source data alongside temporary staging on pod-owned disk. Job cleanup releases the disk. GCS caching would warrant reconsideration if measured retries become expensive.

This extends [0009](0009-catalog-import-scope.md) with an explicit local full-catalog command. Fixtures and the allowlist remain available for everyday development. GKE uses full mode. Measure peak storage, import time and concurrent search latency before promoting the production schedule.

[Worker guide](../../services/catalog-relational-worker/README.md) · [GKE runbook](../../docs/runbooks/relational-catalog-refresh.md)

[ADR 0020](0020-resume-snapshot-downloads.md) extends local cache reuse to partial downloads and specifies byte-range retries in production scratch.

[ADR 0026](0026-partitioned-recording-staging.md) replaces song rows in SQLite staging with partition files on the same job-owned scratch volume.

[ADR 0031](0031-core-catalog-import.md) records the surviving core-snapshot workflow and the superseded implementation choices.
