# 0028. Prototype a separate weekly core relational importer

**Superseded · 2026-11-28**

Evaluate the core dump beside the earlier publisher. Give it a separate Python CLI, image, Kubernetes Jobs, Task entry points, verified cache and isolated destination. Load selected tables into disposable PostgreSQL and project in SQL. [ADR 0034](0034-local-catalog-destination.md) replaces the prototype's local destination.

Keep eligibility, RPC, validation, atomic switch and 48-hour rollback. Include format in replay identity. Test private index builds. Compare correctness, elapsed time, search latency and total cost on equivalent inputs before selecting one writer. Keep cloud schedules suspended during evaluation.

[resumable preparation decision](0029-resumable-relational-preparation.md) · [Historical checkpoints](../EVIDENCE.md#exact-historical-records) · [Weekly snapshot decision](0003-musicbrainz-snapshot-imports.md) · [Publication decision](0004-catalog-generations.md) · [Cache and Jobs](0019-snapshot-cache-and-jobs.md) · Relational worker (`services/catalog-relational-worker/README.md` at `23cbd88`) · Staging runbook (`docs/runbooks/relational-catalog-refresh.md` at `23cbd88`) · [ADR 0031](0031-core-catalog-import.md)
