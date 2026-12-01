# Observability and recovery

Follow the listener's search and the importer's publication as separate operations. A healthy web process can serve an empty or stale catalog. Monitor a known public search alongside web readiness and infrastructure health.

| Operation | Record | Investigate when |
|---|---|---|
| Public search | Request rate, successes, errors, duration distribution and representative known-result checks | Latency or errors rise, a known hit disappears, or one group becomes unexpectedly empty |
| Weekly import | Logical input identity, run ID, generation, phase, counts, validation outcome, duration and last successful publication | A run fails or misses its expected completion, counts change unexpectedly, or catalog age exceeds the expected refresh interval |
| Capacity | Database, index and scratch bytes, CPU, memory, current and retained generation sizes | A full refresh plus the retention window approaches available space, or import contention affects searches |
| Release | Environment, Git revision, image digests, migration Job status, Argo CD sync and health | Migration blocks rollout, pods fail readiness, or the deployed web smoke test fails |

Use structured events with UTC timestamps, unit-bearing field names and bounded metric labels such as group, outcome and phase. Keep per-run identifiers in logs or traces. Exclude raw listener queries, tokens, connection strings and signing material. Sanitize dependency errors before logging or displaying them. Page on user impact or a time-sensitive threat to a successful refresh. Establish alert thresholds and the responsible operator from measured behavior. [Google SRE monitoring guidance](https://sre.google/sre-book/monitoring-distributed-systems/)

## Recovery checks

- **Failed candidate.** Inspect the manifest, validation report and last successful pointer. Verify a known search still resolves to the active edition. Address the failed stage and retry the same logical input with a fresh attempt. Check scratch reclamation independently.
- **Incorrect published data.** Identify the displaced validated generation inside its 48-hour retention window. Roll back through the catalog operation, record both generation IDs and verify a known renamed or removed entity through the public RPC. Ensure pending publishers and cleanup cannot undo recovery.
- **Bad workload.** Restore the previous tested image digest in the environment overlay, reconcile Git and verify the deployed page and RPC against the current schema. If the schema needs repair, test a compatible forward migration. Keep the identity of the active catalog visible during diagnosis.
- **Storage loss.** Generation rollback assumes the database and retained rows are intact. Document the managed Supabase backup/restore capability selected for each environment, its recovery point and time expectations, and rehearse a restore in isolation. Verify the pointer, grants and a public search before redirecting traffic. A rebuild from manifests also depends on the availability of the recorded dumps.

Rehearse data rollback and workload rollback independently in staging. Record the trigger, action, elapsed recovery time and observable verification. Keep benchmark reports traceable to the same environment and release identifiers used during diagnosis. [Catalog publication contract](../../project_plan/catalog.md) · [Delivery recovery](../../project_plan/delivery.md)
