# Catalog worker

One import publishes one dated MusicBrainz snapshot to the search RPC. For released recordings, the worker selects a representative release MBID for artwork during the same snapshot scan. [Selection rule](../../project_context/decisions/0015-release-artwork.md)

## Run a full MusicBrainz import locally

Set up the [pinned CLIs and local Docker engine](../../project_plan/local-development.md), then run from the repository root.

```sh
task dev:import:full
```

The full workflow starts or reuses local Supabase, applies pending migrations, prepares the `discoveri-worker` kind cluster, and imports every eligible artist, recording and Album/EP release group. Use `task dev:import` for the development artist allowlist. After setup, use `task worker:refresh:full` for a repeat run without rebuilding the image. Use the composed task again after worker code changes, a database reset, or cluster removal.

| Local command | Input and outcome |
|---|---|
| `task worker:refresh:full` | Resolve upstream `LATEST`. An already-published input exits with `already_published`. A new input uses any matching archives in the cache, fetches the rest, and publishes full mode. |
| `task dev:import:full -- --snapshot YYYYMMDD-HHMMSS` | Pin an exact upstream date. Use the date from the stopped Job's `loading` event to resume a download even if upstream `LATEST` has advanced. |
| `task dev:import:full -- --offline YYYYMMDD-HHMMSS` | Read a cached or manually supplied dated directory without contacting MusicBrainz. A fresh worker setup may still pull container images. |
| `task dev:import:full -- --release-workers 1` | Run release parsing and normalization inline for comparison or on a CPU-constrained machine. The same option works with subset imports and repeat refreshes. |
| `task dev:import:full -- --load-method copy --batch-size 10000` | Compare typed COPY and a larger batch on a fresh candidate. Subset imports and repeat refreshes accept the same options. |
| `task worker:refresh` | Run the same pipeline with the checked-in development artist allowlist. Accepts the same date options. |
| `task worker:stop` | Stop the active local refresh Job. If several are active, use `task worker:stop -- JOB_NAME` with the name printed at launch. |
| `task worker:integration:kind` | Exercise local and CI Jobs with tiny fixtures in a disposable database and cluster. |

**Existing downloads.** Put `artist.tar.xz`, `recording.tar.xz`, `release-group.tar.xz`, `release.tar.xz`, `SHA256SUMS` and `SHA256SUMS.asc` together in `.local/musicbrainz/YYYYMMDD-HHMMSS/`. Keep them compressed. The normal online command checks a signed upstream manifest and can repair a missing or corrupt archive. Offline mode verifies the files in place. Explicit local fixture directories can use an unsigned checksum manifest. See the [JSON dump index](https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/).

**Disk and restarts.** The Git-ignored cache lives on the host and must be writable through Colima. It survives pod, cluster, and database recreation. Worker-managed dates rotate after all four replacement archives have been verified and parsed. Allow space for two compressed sets during rotation, plus song partitions, SQLite staging, and PostgreSQL data and indexes inside the Docker VM. For scale, the November 25, 2026 release archive alone was listed at 21 GB. Check host disk (`df -h .`) and VM disk (`colima ssh -- df -h /var/lib/docker`) before a full run. Small allowlists still scan the four full inputs. [Example archive sizes](https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/20261125-001001/)

**Watch a download.** When `task worker:refresh:full` or `task worker:refresh` creates a Job, copy the printed `mise exec -- kubectl … logs -f …` command into a second terminal. Every ten seconds as data arrives, `download_progress` shows the archive name, bytes received, and average MiB/s. If the server supplies a total size, it also shows bytes expected and percent complete for that archive. `download_complete` confirms the checksum passed, including for downloads that finish before the first update. A reused archive logs `cache_hit`. The direct worker CLI prints the same events in its own terminal.

**Watch the import.** `archive_verifying` shows when the worker starts hashing an existing archive. For releases, `release_normalization` reports the configured process count, and `archive_decoder` reports the decoder. `archive_progress` gives source records processed and cumulative counts. After the releases finish, `song_dedup_started`, `song_dedup_progress`, and `song_dedup_complete` show the partition pass and finalized song count. `loading_database` reports the combined staged size. `database_load_progress` reports committed batches, `preparing` marks index building and validation, and `published` confirms the new generation is searchable.

**Stop and resume.** From another terminal, run `task worker:stop` to delete the refresh Job and wait for its pod to exit. The host cache keeps downloaded bytes. Run the same refresh mode and pin the same snapshot date to continue. Look for `download_resumed` with the saved offset. MusicBrainz supports byte ranges. A mirror that returns the entire archive, or a partial that fails verification, triggers a clean download. After upgrading the worker, run `task worker:setup` to load the new image before retrying.

**Recovery.** Closing the log stream leaves the Job running. Inspect it with `mise exec -- kubectl --kubeconfig .local/worker-kind/kubeconfig get jobs,pods`. A successful first run prints `published` and counts. The search RPC then reads that generation. After `task supabase:clear`, run the offline full workflow to rebuild from disk. Shutdown or cleanup removes the worker cluster. The next composed import recreates it and reuses cached downloads.

**Switching modes.** Publication history includes the import mode. If a subset displaced a full generation and both have already been published for that date, re-running the full command returns `already_published`. Restore the retained full generation with the rollback command below, or import a newer date in full mode. For a disposable database, the clear-and-offline-rebuild sequence above also works after the retention window.

For staging, production, cleanup, promotion and monitoring use the [GKE runbook](../../docs/runbooks/catalog-refresh.md).

## Verify the worker

Start Docker and run the fixture tests from the repository root. The integration task builds the production worker image and starts a disposable Supabase project on ports 56320–56322. It verifies a container import through anonymous search, then submits a checksummed fixture with missing songs and checks that the previous catalog remains searchable. The host CLI exercises interruption, retry and rollback against the same database, including generation-scoped short-prefix winners.

```sh
task worker:check worker:integration
```

Set `DISCOVERI_TEST_PORT_BASE` to the first of three available consecutive TCP ports to run the disposable integration stack on another range. The default is 56320.

## Run the CLI directly

Start local Supabase and apply any pending migrations. Set `CATALOG_DATABASE_URL` to its direct PostgreSQL URL from `task supabase:status`. The CLI switches to the restricted `catalog_worker` role. For a deployed worker, grant this role to a dedicated login and use a direct or session-pooled connection for the session lock. [Local Supabase setup](../../supabase/README.md)

```sh
task dev:backend
task worker:import -- --mode subset --allowlist services/catalog-worker/artists.yaml
```

For signed inputs the host CLI needs `gpgv` on PATH (on macOS, `brew install gnupg`). The container includes it. The packaged MusicBrainz public key has fingerprint `D5E63B4BDCCE195642948684B8FC2375C777580F`. Changes to that trust root require verifying the replacement against upstream. Set `--cache-dir PATH` to opt into persistent caching in the host CLI. Omit it for temporary downloads. [MusicBrainz signing-key documentation](https://musicbrainz.org/doc/MusicBrainz_Database/Download#ASC_files)

The default source is the date advertised by MusicBrainz in `LATEST`. For a trusted mirror with the same directory layout, pass its HTTPS root with `--dump-base-url`. A local `--directory` takes precedence over remote sources. Use `--snapshot YYYYMMDD-HHMMSS` to pin a remote date, or `--directory /path/to/YYYYMMDD-HHMMSS` for local archives with their `SHA256SUMS`. Use `--mode full` for production. The same CLI runs in the worker image.

Set `--batch-size` to 1–10,000 entities per database load. The default is 2,000. Set `--load-method copy` to use PostgreSQL COPY after applying the additive migration. JSON is the default based on local measurements. The release Job accepts both options in its worker arguments. The `loading_database` event reports the method and batch size. Use fresh disposable databases or unpublished snapshots for comparisons because a previously published input replays without loading. [Bulk-loading decision](../../project_context/decisions/0027-catalog-bulk-load.md)

```sh
docker build -t discoveri-catalog-worker services/catalog-worker
docker run --rm discoveri-catalog-worker --help
```

The worker checks four compressed archives and scans one at a time. The recording archive holds standalone recordings. Released recordings come from tracks in the release archive. Recording MBIDs deduplicate appearances across editions. Only core metadata enters the catalog. [MusicBrainz dump format and licensing](https://musicbrainz.org/doc/Development/JSON_Data_Dumps)

The image streams `release.tar.xz` through XZ Utils with up to four decoder threads and a 256 MiB decoder memory limit. A direct host run can use the same path with XZ Utils 5.4 or newer on PATH (`brew install xz` on macOS). It uses Python's built-in decoder if `xz` is absent. The tar stream goes straight to the reader.

The worker uses two processes by default to parse and normalize release lines in bounded batches. One coordinator appends song occurrences to MBID partitions in source order. It reduces partitions one at a time and splits any partition whose winners exceed the memory target. The first selected payload supplies the song and its credits. The best eligible release supplies artwork. Set `--release-workers` per run to an integer from 1 to 4. A value of 1 runs normalization inline. In Kubernetes, supply the option in the refresh Job's worker arguments.

Subset mode selects by the recording or release group's own artist credits. It resolves collaborators without expanding their other work. Even a small allowlist scans the entire release archive. Budget temporary disk for the largest compressed archive, song partitions, and SQLite staging for artists and albums. Raw partitions include repeated occurrences and are deleted as they are finalized. Set `TMPDIR` to a writable job-owned volume. The Kubernetes full command uses the host cache and reads verified bytes in place. Normal exits remove scratch files. The existing cluster teardown removes the job scratch after a forced stop.

## Publication and recovery

PostgreSQL keeps each attempt in `ingestion.runs`. Its ID is also the candidate generation ID. The report counts source occurrences, selected occurrences, unique emitted entities and invalid records by search group. Invalid data, missing artists, empty groups, unavailable indexes, or a count drop over 20% against the same mode and allowlist block publication. The seed has a different scope and provides no count baseline.

Start with `import_failed` in the Job log or the report on the failed generation. It gives the failing phase, elapsed time and safe error message, plus archive, line and MBID for a malformed source record or SQLSTATE for a database error. The local launcher prints pod termination reasons, exit codes and recent worker logs on failure. If the pod is killed before it reports a failure, use the pod status and the last phase logged.

Rerun the same command after a failure. A fresh attempt replaces an interrupted one. A published snapshot, mode, allowlist digest and pipeline version return the original generation ID, including after rollback. Change `PIPELINE` when a transformation change requires rebuilding the same input.

Operators can inspect switches, restore a displaced generation within 48 hours and run expiry independently. Replace the sample IDs below with the active and retained IDs from the switch history.

```sql
SELECT id, snapshot, mode, status, report FROM ingestion.runs ORDER BY id DESC;
SELECT * FROM ingestion.switches ORDER BY revision DESC;
SELECT ingestion.rollback(4, 3);
SELECT * FROM ingestion.expire();
```

For an offline manual import, pack either synthetic fixture into a dated directory and pass the fixture allowlist to the CLI.

```sh
mise exec -- python tests/fixtures/musicbrainz/pack.py tests/fixtures/musicbrainz/20260101-000000 .local/20260101-000000
task worker:import -- --mode subset --directory .local/20260101-000000 --allowlist tests/fixtures/musicbrainz/artists.yaml
```
