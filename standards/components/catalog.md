# PostgreSQL and Supabase catalog

## Model and SQL style

Scope catalog entities by generation and MBID. Use composite uniqueness and foreign keys that include the generation wherever a relationship belongs to one edition. Represent artist-credit order explicitly, including credited spellings and join text. Distinct recording MBIDs identify distinct performances. Multiple editions of a release group share its identity. Keep future user-owned records and stable entity references independent of generation cleanup.

Use lowercase `snake_case` identifiers, uppercase SQL keywords, explicit column lists and schema-qualified object references in migrations and functions. Give constraints and indexes descriptive names. Express invariants with types, keys, foreign keys, uniqueness and checks. Use set-based operations and bound parameters. Document lock scope, expected cardinality or a surprising plan assumption beside the operation it affects.

## Database ownership and access

Keep staging, run history, inactive rows and worker procedures in private schemas. Expose the versioned search function through the Data API. Use an invoker RPC for validation, with retrieval delegated to the dedicated read-only role. Verify that every base-table lookup is scoped to the resolved active generation. Revoke default `PUBLIC` function execution and excessive grants, including defaults for the creating role. Grant search execution explicitly to `anon` and `authenticated`. Review grants and row-level security policies together in the creating migration. Where a privileged routine is necessary, restrict its owner and callers, fix its search path and qualify referenced objects. [Supabase API security](https://supabase.com/docs/guides/api/securing-your-api) · [Database functions](https://supabase.com/docs/guides/database/functions)

Migration, import and client roles have different duties. Grant the worker only the reads, candidate writes and controlled lifecycle operations it needs. Test with real client roles over the Data API and exercise direct access to private data and ingestion writes. Future Auth-backed user tables require user-scoped policies and cross-user denial tests.

For COPY imports, grant INSERT on a session-local input table and check its namespace, kind and owner before reading it from a privileged function. Merge only into a loading candidate. Keep COPY and the merge in one transaction so a failed entity or credit write rolls back the whole batch.

## Publication, rollback and expiry

1. Bind a private candidate to its manifest, import mode, applicable allowlist revision and pipeline version. Allow writes only while it is being built. Before marking ready, validate relationships, uniqueness, indexes and counts by entity type. Record counts and investigate empty groups or unexplained drops against the last successful run, accounting for an intentional scope change.
2. Serialize changes to the active pointer in the database. Under the lock, re-read current state, verify candidate readiness and freshness, and reject superseded attempts. Use the expected predecessor or equivalent revision guard to protect against a concurrent publish or rollback. Update pointer, timestamps and success record atomically. A failed transaction leaves the previous edition visible.
3. Resolve the active generation once for every RPC and read all groups in a consistent snapshot. A single read statement can provide this guarantee at PostgreSQL's default isolation level. Independent statements at that level can see different commits. [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)
4. Retain a displaced generation for 48 hours from displacement. Roll back through a guarded transaction to a retained, validated generation and record the transition. Run expiry separately from the importer. Under the same lifecycle coordination, recheck inactivity and elapsed retention immediately before removal. A reactivated generation must survive a cleanup selected earlier.

## Migration discipline

For relational loads and preparation, commit each range and its progress in the same transaction. A load receipt identifies the source range and rows merged, including an empty range. Associate the plan with the run manifest and projection version. Require sealed input, session lock ownership and the correct phase for every write. Treat durable derived rows as private until validation and the pointer switch. [Recovery decision](../../project_context/decisions/0029-resumable-relational-preparation.md)


Version ordered migrations in `supabase/migrations/`. Treat applied migrations as immutable. Add compatible structures and grants, backfill with resumable work where needed, deploy compatible readers and retire obsolete structures once all supported callers permit it. Estimate rewrite time, locks and extra disk for large changes. Build derived prefix winners in the document preparation transaction. Check that document rebuild and expiry delete the matching winner rows. Use the migration tool's transaction capabilities deliberately for operations with special requirements, such as concurrent index builds. Rehearse both a clean migration and upgrade from the previous release in a disposable database. [Supabase migrations](https://supabase.com/docs/guides/deployment/database-migrations)

Review evidence includes a failed load, a stale publisher, a successful switch with removed and renamed entities, rollback and an expiry race. Prove a reader sees one complete edition and record peak space with staging, indexes and retained editions present. [Catalog plan](../../project_plan/catalog.md)
