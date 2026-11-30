# 0026. Partition recording deduplication on job scratch

**Superseded · November 28, 2026**

Append selected recording occurrences to files keyed by a prefix of the recording MBID. Reduce each partition in memory and split oversized partitions by more MBID digits. Finalize one catalog payload and one artwork choice per recording. Keep the first selected payload and its ordered credits. Rank artwork independently by status, date, and release MBID. Stage artists and albums in SQLite and load both before streaming songs in MBID order to the candidate generation.

This extends the temporary staging in [ADR 0019](0019-snapshot-cache-and-jobs.md). A sequential scratch pass replaces random SQLite index writes for each song occurrence. Budget disk for duplicates during the scan and for an input partition alongside its reduced or split files. Keep files on the existing job-owned scratch volume and remove raw partitions as they are finalized. Retain the same replay key and publication checks. [Worker plan](../../project_plan/relational-snapshot-import.md) · [Operating guide](../../services/catalog-relational-worker/README.md)

[ADR 0031](0031-core-catalog-import.md) records the surviving core-snapshot workflow and the superseded implementation choices.
