# 0027. Tune catalog batches and support typed PostgreSQL COPY

**Superseded · 2026-11-28**

The earlier JSON loader used 2,000 rows by default, with 1–10,000 supported. On 95,751 entities, JSON averaged 1.66 s at 500, 1.52 s at 2,000 and 1.46 s at 10,000. Typed COPY took 1.74 s at 10,000. The default captured most gains with smaller transactions and buffers.

Typed COPY uses an owner-initialized, session-local stage with INSERT-only worker access. Verify ownership and merge entities and credits with a guarded function in one transaction. Both loaders used the lock-owning session. JSON remained during rolling upgrades.

[ADR 0004](0004-catalog-generations.md) · [Catalog plan](../../project_plan/catalog.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · [ADR 0031](0031-core-catalog-import.md)
