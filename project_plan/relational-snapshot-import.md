# MusicBrainz core snapshot importer

The worker in `services/catalog-relational-worker/` publishes a complete weekly catalog from the MusicBrainz core PostgreSQL export. Run it as a Kubernetes Job for bootstrap or recovery and as a weekly CronJob after staging verification. A local full refresh uses the same image and publishes to the dedicated Supabase destination. [Worker guide](../services/catalog-relational-worker/README.md) · [Deployment runbook](../docs/runbooks/relational-catalog-refresh.md)

```mermaid
flowchart LR
    A[Signed core snapshot] --> B[Verified archive cache]
    B --> C[Scratch PostgreSQL]
    C -->|Typed COPY ranges| D[Private catalog candidate]
    D --> E[Resumable search preparation]
    E -->|Validate and switch pointer| F[Published search catalog]
```

| Boundary | Contract |
|---|---|
| Snapshot | Resolve a dated export and verify the signed SHA-256 manifest, schema sequence, required tar members and decoder completion. Reuse a verified local cache or job-owned scratch in hosted environments. [Source contract](../services/catalog-relational-worker/SOURCE.md) |
| Projection | Include standalone recordings and Album/EP release groups. Preserve ordered credits, aliases and artwork selection. Full mode includes all eligible entities. Subset mode selects by allowlist and includes collaborators required by selected credits. [Scope decision](../project_context/decisions/0009-catalog-import-scope.md) |
| Destination | Relay typed COPY ranges through a scoped direct database session. Seal the full load, build search data in resumable transactions, validate, then switch the active generation. [Catalog plan](catalog.md) |
| Operations | Use separate maintenance credentials. Review durable state before resuming an interrupted run. Rollback uses the displaced generation within 48 hours. [Recovery guide](relational-publication-recovery.md) |
| Verification | Import two dated core fixtures in disposable Supabase and kind. Compare fingerprints and ordered anonymous responses, then exercise replay, rollback and expiry. [Integration suite](../tests/integration/check_relational_import.py) |

Measure full-scale runtime, memory, peak disk, and search latency with active and retained generations before promoting a hosted schedule. Keep scratch, archive caches and deployment credentials outside Git. [Throughput results](relational-import-throughput.md) · [Acceptance](acceptance.md)
