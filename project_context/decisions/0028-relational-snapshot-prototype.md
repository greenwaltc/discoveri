# 0028. Prototype a separate weekly core relational importer

**Accepted · November 28, 2026**

Discoveri will evaluate the cost of rebuilding its catalog from the MusicBrainz core relational dump. Give the prototype its own Python service, CLI, image, Kubernetes workload, named development tasks, verified local archive cache and isolated local destination. A run loads selected tables into job-owned scratch PostgreSQL and projects the Discoveri catalog in SQL. Keep the JSON workflow independently runnable.

Use the existing catalog eligibility, public search contract, validation, atomic publication and 48-hour rollback. Include the source format in replay identity. Test private candidate index construction on the isolated target. Compare correctness, end-to-end time, search latency and total resource cost on equivalent input before selecting a production publisher. Cloud schedules stay suspended during evaluation. This extends the weekly snapshot and cache decisions for a second source path. Production adoption is open. The [resumable preparation decision](0029-resumable-relational-preparation.md) adds bounded preparation and recovery to this prototype.

[Implementation checkpoints](../../project_plan/relational-snapshot-import.md) · [Weekly snapshot decision](0003-musicbrainz-snapshot-imports.md) · [Publication decision](0004-catalog-generations.md) · [Cache and Jobs](0019-snapshot-cache-and-jobs.md)

[Relational worker](../../services/catalog-relational-worker/README.md) · [Staging runbook](../../docs/runbooks/relational-catalog-refresh.md)
