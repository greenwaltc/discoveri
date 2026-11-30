# Relational catalog refresh

The worker publishes to the Supabase project serving its environment. When upgrading a database with a previous import Job, retire that writer before applying the import API migration. Use the disposable integration task for fixtures and the staging overlay for a hosted rehearsal. [Worker guide](../../services/catalog-relational-worker/README.md) · [Architecture decision](../../project_context/decisions/0031-core-catalog-import.md)

1. Give staging a separate Supabase database. Apply `supabase/migrations/` before applying the Kubernetes overlay. Create a login that can set `catalog_worker` and store its direct, TLS-verified PostgreSQL connection string in the `catalog-relational-worker-db` Secret at key `url`. Give the `catalog-relational-maintenance-db` Secret its own login with `catalog_maintenance` at key `url`. [Catalog access](../../standards/components/catalog.md#database-ownership-and-access)
2. Pin the tested CI image digest in the environment overlay with `kustomize edit set image discoveri-catalog-relational-worker=ghcr.io/greenwaltc/discoveri/catalog-relational-worker@sha256:DIGEST`. Render with `kustomize build deploy/kubernetes/relational-overlays/staging` and reconcile in the intended namespace. The CronJob is suspended. Its schedule is Sunday at 03:00 America/Denver.
3. Confirm scratch disk quota and database capacity, then create a one-off Job with `kubectl create job --from=cronjob/catalog-relational-refresh relational-rehearsal`. Follow `kubectl logs -f job/relational-rehearsal`. Look for `published` with the expected snapshot and nonempty catalog counts. Verify an anonymous search against the staging endpoint.
4. After the run, check that finished Jobs and their ephemeral claims are reclaimed. During the rehearsal, measure free disk, resource use and search latency with a retained generation. The initial scratch request is 192 GiB and needs validation at full scale. Transfer retries can resume within a running pod. A replacement cloud Job receives fresh scratch.
5. For an import failure, inspect the generation, phase, SQLSTATE and last successful publication. Search should still resolve to the active generation. Launch a manual Job from `cronjob/catalog-relational-expire` to check catalog age and expire eligible generations. Exercise pointer rollback and verify results over the RPC. [Recovery commands](../../services/catalog-relational-worker/README.md#verify-and-operate)

Enable one scheduled publisher per destination after verifying the staging rehearsal. Roll back using `ingestion.rollback(expected_active, target)` while the displaced generation is still within its 48-hour retention window. Verify the active pointer and known anonymous searches after a switch.

For local diagnosis, check `task relational:status`. It reports publication in the `discoveri` project that serves the local app. The preparation phase and last committed range are durable. Retry the same signed snapshot to resume a sealed candidate. For an older unsealed generation, use the explicit inspection and recovery workflow. [Operator commands and capacity](../../services/catalog-relational-worker/README.md#verify-and-operate)

For a legacy full run with independent count evidence, use the explicit adoption command. Follow `adoption_progress` for entities whose credits passed and final entity count validation. An older running worker exposes elapsed time and database waits through `task relational:status`. Publish through the normal search validation and pointer switch. For a receipted run, retry the same pinned snapshot with the same projection version and scope. Deploy the forward migrations before rolling out a worker that records receipts. [Recovery commands](../../services/catalog-relational-worker/README.md#verify-and-operate)

## Stage release context for the active local catalog

Read the active generation, snapshot, archive digest, scope and publication revision from the local database. Confirm the signed cache entry and available space on the host and in Colima. The explicit task targets the full local catalog and uses the cached snapshot.

```sh
task relational:stage-release-context -- --generation GENERATION_ID --offline SNAPSHOT_ID
```

Follow the Job with `task relational:logs` and inspect `active_release_context` through `task relational:status`. A retry with the same generation and snapshot skips committed source ranges. Once the official ranges are sealed, it resumes database preparation from the stored recording and ranking cursors. Record the `release_context_staged` event and the completed counts.

Verify source and destination official counts and digests, ranking field counts, and the recorded publication revision. From a local operator PostgreSQL session, call `ingestion.select_active_release_context(GENERATION_ID, PUBLICATION_REVISION, true)` to select the completed context and fields atomically. Check both anonymous RPCs and compare short-query ordering. Call the same function with `false` to restore the prior ranking selection for that generation. The guard rejects a changed catalog pointer or publication revision.
