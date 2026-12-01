# 0019. Cache one MusicBrainz snapshot locally and use job-owned scratch on GKE

**Accepted · 2026-11-27**

Use one image and ledger for manual and weekly Jobs. Pin and verify a signed dated manifest and archive digests. Replay an already published input before archive access, even after rollback. Expiry uses a separate restricted login.

Mount a Git-ignored host cache into local kind through Colima. Replace atomically and rotate managed files after verification. Use pod-owned disk on GKE for compressed input and staging, reclaimed with the Job. Consider GCS if retry costs warrant it.

Support explicit local full imports alongside fixtures and subset development. GKE runs full mode. Measure peak storage, runtime and concurrent search latency before schedule promotion.

[0003](0003-musicbrainz-snapshot-imports.md) · [0009](0009-catalog-import-scope.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · GKE runbook (`docs/runbooks/relational-catalog-refresh.md` at `23cbd88`) · [ADR 0020](0020-resume-snapshot-downloads.md) · [ADR 0026](0026-partitioned-recording-staging.md) · [ADR 0031](0031-core-catalog-import.md)
