# 0027. Tune catalog batches and support typed PostgreSQL COPY

**Accepted · November 28, 2026**

Use 2,000 entities per JSON batch by default. On a disposable local Supabase instance, 2,000-row batches loaded a 95,751-entity sample in 1.52 seconds on average. The previous 500-row default took 1.66 seconds. At 10,000 rows, JSON took 1.46 seconds, and typed COPY took 1.74 seconds. Choose 2,000 for most of the measured gain with smaller transactions and in-memory batches. Keep the supported 1–10,000 range.

Expose typed COPY as an import option for benchmarking on the deployed database. The loader streams into a session-local temporary table and merges its rows and ordered credits in one transaction. Give the worker INSERT access to that table and execute access to the guarded merge. Initialize the table under the function owner and verify ownership before the merge. Keep the JSON loading function for rolling upgrades.

This extends [ADR 0004](0004-catalog-generations.md) at the import boundary. Both methods load a private candidate on the same session that holds the import lock. Apply the additive migration before using COPY. [Catalog plan](../../project_plan/catalog.md) · [Worker guide](../../services/catalog-worker/README.md)
