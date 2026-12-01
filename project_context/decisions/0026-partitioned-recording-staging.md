# 0026. Partition recording deduplication on job scratch

**Superseded · 2026-11-28**

Partition recording occurrences by MBID prefix on Job scratch. Reduce in memory, splitting oversized buckets by more digits. Keep the first payload and ordered credits. Choose artwork independently by status, date and release MBID. Load SQLite-staged artists and albums before streaming songs in MBID order.

Sequential writes replaced per-occurrence SQLite index updates. Budget for duplicates and concurrent raw/reduced files. Delete raw partitions after finalization. Replay and publication guards carried forward.

[ADR 0019](0019-snapshot-cache-and-jobs.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · [ADR 0031](0031-core-catalog-import.md)
