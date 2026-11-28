# Catalog worker

One import publishes one dated MusicBrainz snapshot to the search RPC. For released recordings, the worker selects a representative release MBID for artwork during the same snapshot scan. [Selection rule](../../project_context/decisions/0015-release-artwork.md)

Start Docker and run the fixture tests from the repository root. The integration task builds the production worker image and starts a disposable Supabase project on ports 56320–56322. It verifies a container import through anonymous search, then submits a checksummed fixture with missing songs and checks that the previous catalog remains searchable. The host CLI exercises interruption, retry and rollback against the same database, including generation-scoped short-prefix winners.

```sh
task worker:check worker:integration
```

Set `DISCOVERI_TEST_PORT_BASE` to the first of three available consecutive TCP ports to run the disposable integration stack on another range. The default is 56320.

## Import a snapshot

Start local Supabase and apply any pending migrations. Set `CATALOG_DATABASE_URL` to its direct PostgreSQL URL from `task supabase:status`. The CLI switches to the restricted `catalog_worker` role. For a deployed worker, grant this role to a dedicated login and use a direct or session-pooled connection for the session lock. [Local Supabase setup](../../supabase/README.md)

```sh
task supabase:start supabase:migrate
task worker:import -- --mode subset --allowlist services/catalog-worker/artists.yaml
```

The default source is the date advertised by MusicBrainz in `LATEST`. For a trusted mirror with the same directory layout, pass its HTTPS root with `--dump-base-url`. A local `--directory` takes precedence over remote sources. Use `--snapshot YYYYMMDD-HHMMSS` to pin a remote date, or `--directory /path/to/YYYYMMDD-HHMMSS` for local archives with their `SHA256SUMS`. Use `--mode full` alone for production. The same CLI runs in the worker image. Set `--batch-size` to the maximum entities per database load (1–10,000, default 500). This applies per invocation and bounds the in-memory batch.

```sh
docker build -t discoveri-catalog-worker services/catalog-worker
docker run --rm discoveri-catalog-worker --help
```

The worker checks four compressed archives and scans one at a time. The recording archive holds standalone recordings. Released recordings come from tracks in the release archive. Recording MBIDs deduplicate appearances across editions. Only core metadata enters the catalog. [MusicBrainz dump format and licensing](https://musicbrainz.org/doc/Development/JSON_Data_Dumps)

Subset mode selects by the recording or release group's own artist credits. It resolves collaborators without expanding their other work. Budget temporary disk for the largest compressed archive plus selected rows in SQLite. Even a small allowlist scans the entire release archive. Set `TMPDIR` to a writable job-owned volume. Normal exits remove scratch files. Dispose of the job's scratch volume after a forced stop.

## Publication and recovery

PostgreSQL keeps each attempt in `ingestion.runs`. Its ID is also the candidate generation ID. The report counts source occurrences, selected occurrences, unique emitted entities and invalid records by search group. Invalid data, missing artists, empty groups, unavailable indexes, or a count drop over 20% against the same mode and allowlist block publication. The seed has a different scope and provides no count baseline.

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
