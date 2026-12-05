# Local MusicBrainz core catalog refresh

Prepare the private generation, then switch readers. Rehearse with `task relational:integration`. Regular full and subset jobs target local Supabase. Publishing a subset makes it the served catalog.

1. Use `task supabase:status` to confirm the intended project. Check free space on the host, in the Docker VM and on the database volume. Budget for the archive, scratch database, temporary search data, WAL, indexes, active catalog and candidate. [Worker source contract](../../services/catalog-relational-worker/SOURCE.md)
2. Run `task relational:refresh:full -- --snapshot SNAPSHOT_ID` to pin a dated source, or use `--offline SNAPSHOT_ID` with an already verified cache entry. The task prints a job reference. Watch it with `task relational:logs -- JOB_NAME`. Use `task relational:status` to report the active generation and committed work.
3. After the job succeeds, confirm its generation is active and verify an anonymous RPC response for an expected artist, album or recording. A replay of an already published input reports its original generation. Compare that with the current active generation before calling the replay a publication. [RPC contract](../../contracts/search/README.md)
4. On failure or interruption, inspect the last committed phase. Retry the same snapshot and scope to resume eligible work from durable receipts. Use `task relational:stop -- JOB_NAME` to cancel a running job. The staged cache can be reused. Stop the worker cluster with `task relational:shutdown` or stop both local services with `task dev:shutdown`.

Roll back on the destination with `ingestion.rollback(expected_active, target)`. Require the expected active generation and a target within 48-hour retention. Verify expected rows through both RPCs. Use `task relational:expire` for the separate, scoped maintenance job.

## Rehearse with a real catalog subset

The runner reads the pinned local catalog and rebuilds search in a disposable project from judgments, exact-name competitors, canonical targets and credits. It scores historical and canonical RPCs within that sample. [Benchmark](../../tests/performance/musicbrainz-search-relevance.md)

```sh
task search:canonical:subset -- \
  --archive .local/musicbrainz-canonical/musicbrainz-canonical-dump-20261203-080003.tar.zst \
  --evidence-dir .local/musicbrainz-canonical/real-subset --preview \
  --exclude-competitor 033e7b64-d0ad-4e85-836a-3936259800e5 \
  --exclude-competitor 2e5c1053-fe74-439e-ae15-4d201390438c
```

The two unjudged competitors redirect to recordings absent from the November 28 core. The unrestricted rehearsal records the failed audit in `audit.json`. Full imports require a compatible pair and the full audit. [Qualification](../../tests/performance/musicbrainz-canonical-qualification.md)

Omit `--preview` for unattended verification and automatic shutdown. With `--preview`, keep the command open and launch Flutter from another terminal. Set the two environment values to empty for this invocation so the launcher reads the preview file.

```sh
SUPABASE_URL= SUPABASE_PUBLISHABLE_KEY= \
  DISCOVERI_SUPABASE_DEFINES=.local/musicbrainz-canonical/real-subset/flutter.json \
  task dev:warm-start
```

Press Enter in the rehearsal terminal to stop its Supabase project and remove the temporary Flutter config. The score files stay in the evidence directory.

## Stage and audit a canonical revision

Install `zstd` for the host command and set `RELATIONAL_DATABASE_URL` to the destination worker's direct PostgreSQL URL. Use the pinned source's core SHA-256 from the import ledger and the canonical SHA-256 published alongside the dated archive. Worker streams both redirect CSVs into private typed stages.

```sh
task relational:stage-canonical -- --generation GENERATION --core-digest CORE_SHA256 --sha256 CANONICAL_SHA256 --archive PATH_TO_TAR_ZST
task relational:check-canonical-stage
```

Use `--download YYYYMMDD-HHMMSS` in place of `--archive` to fetch the archive or reuse it in `.local/musicbrainz-canonical`. The audit event includes the revision ID, counts, and sample source IDs for missing targets. Reusing the same archive and generation returns the saved audit. Reads continue to use their published catalog during staging.

## Publish or roll back a canonical revision

After staging succeeds, select the revision with `ingestion.select_canonical(generation, expected_revision, next_revision)`. Supply SQL `NULL` for the first selection for a generation. For later switches use the current revision ID so concurrent changes stop the switch. Use the same operation to restore an earlier audited revision. Exercise both HTTP RPCs after switching.

For a full or subset refresh after cutover, put the pinned archive in the local worker cache `.local/musicbrainz-core/` and pass its filename and checksum to the composed refresh task.

```sh
task relational:refresh:subset -- --offline SNAPSHOT_ID --canonical-archive ARCHIVE_NAME.tar.zst --canonical-sha256 CANONICAL_SHA256
```

A subset refresh expands its scope to include redirect destinations and their credits from the same core dump. Its input identity includes the archive digest. If a redirect destination is absent from the pinned core itself, the audit rejects the candidate and keeps the last published pair available. To recover a paused refresh, supply the original core snapshot and the same canonical archive and checksum.

Historical prefix winners remain available to the pre-cutover path. Canonical search resolves live prefix matches before applying its result limit. A revision therefore has no prefabricated result list to invalidate during rollback.

## Restore release context for an existing generation

Use `task relational:status` to confirm the active generation, signed core snapshot and publication revision. For a full local generation with a cached source, run:

```sh
task relational:backfill-release-context -- --generation GENERATION_ID --offline SNAPSHOT_ID
```

Worker resumes committed ranges and checks the publication revision before activating the prepared fields. Expect a `catalog.release_context_activated` event. Confirm the selected context and ranking revision with `task relational:status`, then query both RPCs.
