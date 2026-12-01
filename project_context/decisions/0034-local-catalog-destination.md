# 0034. Publish local imports to the development database

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-30**

Use the root `discoveri` Supabase project for both local Flutter search and worker publication. Keep the import Job and its temporary PostgreSQL instance in kind. Load and prepare each generation privately in Supabase, then use the existing validated pointer switch so searches continue during a refresh.

A one-time transfer preserves the existing full snapshot. Future imports build candidates directly in the destination. Tests and benchmarks continue to use disposable databases. Hosted staging and production each use their own project.

This replaces the local destination choice from the [importer prototype](0028-relational-snapshot-prototype.md) and clarifies the [core import decision](0031-core-catalog-import.md). [Local workflows](../../project_plan/local-development.md#local-development-workflows) · [Publication contract](../../project_plan/catalog.md#publication-contract)
