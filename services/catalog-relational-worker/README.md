# MusicBrainz core relational importer

Use this prototype to import MusicBrainz's weekly core relational export into a separate Discoveri catalog. It verifies the archive, streams selected tables into job-owned PostgreSQL, projects songs, albums/EPs, and artists in SQL, then publishes through the standard catalog ingestion functions. See the [source contract](SOURCE.md) and [implementation checkpoints](../../project_plan/relational-snapshot-import.md).

## Run locally

Install the pinned tools and prepare Colima once, following the [local setup guide](../../project_plan/local-development.md). From the repository root, run the full import or the artist subset.

```sh
task relational:refresh:full
task relational:refresh:subset
```

Each command starts or reuses dedicated Supabase and kind resources, builds the image, and starts one Job. The relational API listens at `http://127.0.0.1:55321`. The Job prints its log command and emits download progress, source table counts, phase timings and the published generation ID. Subset mode reduces the destination catalog and still reads the complete upstream archive. Run `mise exec -- supabase --workdir .local/relational status` to get the publishable key for that endpoint.

Use `task relational:status` to list Jobs and `task relational:logs -- JOB_NAME` to follow a selected Job. Cancel one using `task relational:stop -- JOB_NAME`. Re-run with the same date and mode to resume the transfer, or rebuild later from a date already cached.

```sh
task relational:refresh:full -- --snapshot 20261128-002205
task relational:refresh:full -- --offline 20261128-002205
task relational:shutdown
```

The local worker inherits DNS from the kind node because it connects directly to MusicBrainz and the Docker gateway. [Kubernetes pod DNS policy](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/#pods-dns-policy)

The Git-ignored cache at `.local/musicbrainz-core/` retains the latest verified archive and any partial replacement bytes. Shutdown removes the worker cluster and stops the destination while preserving the cache and destination volumes. Run `task relational:expire` to expire eligible generations using the separate maintenance login. A repeated published input returns the original generation before opening the archive. To rehearse a rebuild, use a disposable stack from the integration task. Or clear the dedicated local destination with `mise exec -- supabase --workdir .local/relational db reset --no-seed` when its catalog can be discarded.

Check Docker VM and host disk headroom before a full import. Allow for the compressed archive and temporary PostgreSQL tables, sort files and indexes. The destination also needs space for the new candidate alongside the active and retained catalogs. Full-scale sizing is pending.

## Verify and operate

For performance development, follow the [throughput implementation guide](../../project_plan/relational-import-throughput.md). Its checkpoint ledger tracks the control, experiments and combined rehearsal.

```sh
task relational:check
task relational:integration
task relational:integration -- --kind
task relational:integration -- --partitioned
```

The integration runs use disposable destinations and small paired snapshots. The partitioned run tests building GIN indexes on a private generation and attaching them after the build. The regular relational workflow uses the standard catalog migrations. See the [deployment runbook](../../docs/runbooks/relational-catalog-refresh.md) for staging.
