# PostgreSQL and Supabase catalog

Scope catalog relationships by generation and MBID. Read a single pinned generation during subset extraction. Preserve artist-credit order, credited spellings, join text, release-group identity, and recording identity.

Use schema-qualified references and explicit column lists. Express invariants with keys, foreign keys, uniqueness and checks. Keep both catalog and legacy import history private. Verify access with the actual client roles.

Apply new schema changes through versioned migrations. Verify fresh installations and populated upgrades on disposable databases. For changes to preserved data, compare row counts and sampled records, constraints, indexes, and effective privileges. [Baseline migration](../../supabase/README.md) · [Catalog plan](../../project_plan/catalog.md)
