# Deploy and operate catalog refresh on GKE

The worker and maintenance CronJobs share a tested Linux/amd64 image. The refresh Job uses the four signed MusicBrainz JSON archives and publishes a private candidate through the database routines. An hourly maintenance Job expires failed or displaced generations under the publication lock and logs the age of the active import. The initial overlays suspend both schedules. Once promoted, production refreshes Sundays at 03:00 America/Denver.

## First deployment

1. Provision the environment namespace, managed Supabase project and cluster connectivity. Apply the Supabase migrations first. Use a direct or session-pooled Postgres connection with verified TLS. The import lock lives on one connection for the whole run. Check managed idle-session and statement timeouts against the source scan and index preparation times.
2. Provision separate database logins and grant `catalog_worker` to the import login and `catalog_maintenance` to the expiry login. Each login needs permission to assume its role. In that namespace, inject their connection strings as Secrets named `catalog-worker-db` and `catalog-maintenance-db`, each with the key `url`. Configure registry pull access for both service accounts if the GHCR package is private.
3. Check that the GKE PD CSI driver and `standard-rwo` StorageClass are available and its reclaim policy is `Delete`. The cloud overlay requests a **128 GiB** generic ephemeral volume for scratch. This, the initial CPU/memory requests and the 72-hour deadline are rehearsal settings. Watch disk usage during archive scanning, song partition reduction, and database loading. Raw song partitions contain duplicate occurrences. Budget Supabase separately for active, candidate and retained generations, indexes, WAL and index-build scratch.
4. The Catalog worker GitHub workflow tests the image on fixtures and publishes the exact tested image to GHCR on `main`. Take its digest from the publishing job summary. From the staging overlay directory run the following commands, substituting that digest. Commit the pin and reconcile the staging overlay with Argo CD. Each cloud overlay carries a placeholder until its first release.

   ```sh
   cd deploy/kubernetes/overlays/staging
   mise exec -- kustomize edit set image "discoveri-catalog-worker=ghcr.io/greenwaltc/discoveri/catalog-worker@sha256:REPLACE_WITH_64_HEX_DIGITS"
   mise exec -- kustomize build .
   ```

5. Run a full staging Job from the deployed template. Use a unique name on each invocation. In a second terminal, run the [staging search benchmark](../../project_plan/acceptance.md#performance-decision) during ETL and index preparation. Record peak scratch/database bytes, elapsed time, counts and p95 with 20 users both steady and during import. The ceiling is 300 ms in each condition, preferably under 200 ms. Run the maintenance template once in staging and verify its output and disk reclamation.

   ```sh
   job="catalog-bootstrap-$(date -u +%Y%m%d%H%M%S)"
   kubectl -n discoveri-staging create job "$job" --from=cronjob/catalog-refresh
   kubectl -n discoveri-staging logs -f "job/$job" --pod-running-timeout=10m
   kubectl -n discoveri-staging get job "$job"
   ```

   The worker defaults to 2,000 entities per JSON batch. To compare typed COPY or different batch sizes, set `--load-method` and `--batch-size` in the worker arguments for a Job against a disposable database. Check the `loading_database` and `database_load_complete` events. Both methods use the same published-input replay key. [Bulk-loading decision](../../project_context/decisions/0027-catalog-bulk-load.md)

6. After the rehearsal and promotion approval, pin the same digest in the production overlay. In that same reviewed change, set its `/spec/suspend` patch value to `false` to enable both schedules. Reconcile the approved revision. Bootstrap immediately by running the same command in `discoveri-production`. A later weekly run exits early if the input was published already. Verify storage reclamation for completed and failed Jobs with `kubectl -n discoveri-production get jobs,pvc` and check GKE disks after the ten-minute Job TTL.

## Monitor and recover

- Follow the Job logs during transfer. Each `download_progress` event reports the compressed archive, bytes received and average MiB/s. The worker includes a percentage when it knows the total size and emits `download_complete` after checksum verification.
- A transient transfer failure retries from the saved offset in the pod's scratch volume. A replacement GKE Job starts with freshly provisioned scratch. Local kind keeps partial files across Job cancellation and recreation in its host cache.
- In central logs, `archive_decoder` reports the release decoder and its limits, and `release_normalization` reports the configured process count. Use `archive_progress` for scan progress, `song_dedup_complete` for raw and finalized partition bytes, `database_load_progress` for committed batches, and `preparing` and `prepared` for index building and validation. Compare the maintenance event’s `active_snapshot` with upstream `LATEST`, allowing for the weekly cadence. Alert on a failed/missed refresh, publication age beyond the weekly interval plus measured runtime, or missing maintenance events. A seed-only or empty database reports null freshness. Exercise a known public search after `published`.
- A failed import leaves the previous generation visible. Find `import_failed` in Job logs or inspect `ingestion.runs.report` from an operator session for the phase, source record or SQLSTATE. If the worker cannot report the error, check pod termination status alongside its last logged phase. Correct the failure and create another manual Job. Transient failures get bounded retries inside the worker against its pinned source. To retry an exact date, append `--snapshot YYYYMMDD-HHMMSS` to the new Job’s worker arguments before creating it.
- Roll back to the displaced generation within 48 hours using the [worker recovery commands](../../services/catalog-worker/README.md#publication-and-recovery). A replay of the rolled-back input preserves the operator’s decision. Exact historical reconstruction from scratch depends on upstream archive availability.
