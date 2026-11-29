# Implement the weekly MusicBrainz core relational import

Build a second, independently runnable importer. A developer should be able to run `task relational:refresh:full` from a prepared host, watch a whole core dump become searchable, and run the JSON import beside it against a different database. The output boundary is the existing Discoveri catalog and its anonymous `search_catalog_v1` RPC. Production adoption is a later decision. [Accepted design](../project_context/decisions/0028-relational-snapshot-prototype.md) · [Catalog contract](catalog.md) · [Search contract](../contracts/search/README.md)

```mermaid
flowchart LR
    M[Dated core dump] --> V[Verify and cache archive]
    V --> S[Job-owned scratch PostgreSQL]
    S -->|Project entities and ordered credits| R[Isolated Discoveri destination]
    R -->|Prepare, validate, publish| Q[Search RPC on relational destination]
    J[Existing JSON worker] --> D[Existing Discoveri destination]
    D --> P[Search RPC on JSON destination]
    Q --> T[Parity and timing comparison]
    P --> T
```

### How Sol should work through this guide

On every handoff, read [AGENTS.md](../AGENTS.md), [status](../project_context/STATUS.md), and the checkpoint ledger below. Inspect the current diff before editing. Start at the first pending checkpoint whose prerequisites have passed. Each checkpoint is sized for a focused implementation prompt. Complete its steps and run its exit checks through the named entry points. Where a task is described as a deliverable, create it before using it. Use the project's mise-pinned tools and disposable destinations for tests.

**After every completed checkpoint, edit its row in this document before moving on.** Replace “Pending” with “Verified”, add the date, exact command or linked reproducible test, observed result, and any deviation. Link longer evidence in the appropriate test or benchmark report. If a check fails or needs an unavailable environment, record “Partial”, the evidence so far, the specific blocker, and the next command to run. Resume that row on the next implementation turn. Update project status at meaningful milestones. Keep secrets, raw dumps and large logs outside Git.

| Checkpoint | Status | Evidence, deviations, and next action |
|---|---|---|
| 1. Source contract and paired fixtures | Pending | Start here |
| 2. Isolated runtime and destination | Pending | |
| 3. Verified acquisition and recovery | Pending | |
| 4. Scratch PostgreSQL loader | Pending | |
| 5. Catalog projection | Pending | |
| 6. Publication and recovery | Pending | |
| 7. Local and cloud workflows | Pending | |
| 8. Private index-build experiment | Pending | |
| 9. Comparative rehearsal and handoff | Pending | |

### 1. Pin the source contract and build paired fixtures

1. Inspect one dated full export. Record its URL, signature/checksum convention, archive layout and schema sequence. Find the matching immutable revision of the MusicBrainz schema **and export column order**. Capture a table-to-field map in the new service. Start with recordings, artists, release groups, aliases, type lookups, ordered artist credits, tracks, media, releases, status and release events/dates. Identify any additional required members from actual exported data. Resolve differences between current upstream source and the selected dump here. [MusicBrainz downloads](https://musicbrainz.org/doc/MusicBrainz_Database/Download) · [Upstream DDL](https://github.com/metabrainz/musicbrainz-server/blob/master/admin/sql/CreateTables.sql)
2. Build tiny, offline relational fixtures representing the same facts as two dated JSON fixtures in [the existing fixture directory](../tests/fixtures/musicbrainz/). Give the relational fixtures their own directory and pack them in real core archive format. Include expected MBIDs, ordered credit parts, aliases and artwork IDs for full and subset mode. Include a rename, addition and removal between dates. Add cases for data tracks, a pregap, a standalone recording, an empty medium, and a duplicate recording on two editions.
3. **Exit check.** Repack twice and compare decoded members and expected rows. Run the JSON fixture through its existing integration entry point. Record the snapshot IDs, upstream revision, exact command and any fixture coverage added. Use equivalent facts as the oracle when real exports have different timestamps.

### 2. Create the independently runnable service and destination

1. Under `services/catalog-relational-worker/`, create a Python CLI, locked dependencies, tests and a separately named Docker image. Follow the [worker standards](../standards/components/worker.md) and [existing image/CI conventions](../.github/workflows/catalog-worker.yml). Keep the JSON package out of its runtime dependencies. Accept explicit full or subset mode, pinned or latest snapshot, and verified offline cache. Validate a nonempty subset allowlist before any transfer. Share the versioned allowlist as data.
2. Give the relational destination its own local Supabase project ID, ports, volumes and scoped login. Apply the repository's catalog migrations from their canonical source. Borrow disposable-stack setup from [the integration suite](../tests/integration/check_snapshot_import.py). Give scratch PostgreSQL a separate run identity, connection and lifecycle. Scope the launcher to relational resources so a default environment variable cannot accidentally select the developer's JSON database.
3. **Exit check.** With JSON services stopped, run the new image's help and offline checks, start the relational destination, and call its migrated RPC. Start the existing stack alongside it. Verify distinct endpoint and database identities, stop the relational stack, and query the original endpoint again. Record the commands and observations.

### 3. Resolve, verify and resume one core archive

1. Resolve the latest complete full export or an explicit date. Pin it across retries. Record the signed metadata, expected digest, source format, snapshot, mode, allowlist digest and transformation version. Separate metadata resolution from archive acquisition so checkpoint 6 can check for replay between them.
2. Stream the core archive into a digest-bound partial file. Validate HTTP range responses and final length, verify the complete digest, then atomically publish the cache file. Keep one verified date under a distinct Git-ignored host cache. Rotate only after replacement verifies. On GKE use run-owned disk. Emit byte counts, rate, cache hits, resumed offset and actionable transfer errors. [Cache policy](../project_context/decisions/0019-snapshot-cache-and-jobs.md) · [Resume policy](../project_context/decisions/0020-resume-snapshot-downloads.md)
3. **Exit check.** Against a local HTTP fixture, interrupt mid-transfer, restart, and assert the requested offset and final bytes. Test a server ignoring Range, a bad signature, a checksum mismatch, failed replacement preserving the previous cache, and verified offline reuse. Keep the fixture signing key distinct from the production trust root. Record one real upstream signature verification separately.

### 4. Load the selected tables into run-owned PostgreSQL

1. Start scratch PostgreSQL with a pinned compatible version and bounded readiness wait. Let the Job own its process and data directory. Stream allowlisted regular tar members through PostgreSQL text `COPY FROM STDIN` with explicit column lists matching checkpoint 1. Preserve null markers, literal backslashes, tabs and Unicode. Read through decoder completion. Avoid storing an expanded copy of the archive alongside the scratch database.
2. Reject unsupported schema sequences, missing or duplicate required members, unexpected row layouts and corrupt streams before projection. Archive order may vary. Validate the sequence before accepting the loaded tables. Build join indexes after bulk load, analyze the required tables, and log table, row counts, elapsed time, free disk and peak scratch use. Close scratch on success, exception and cancellation.
3. **Exit check.** Load the fixture through the real CLI and inspect exact PostgreSQL values for null, empty string and escaped text. Repeat with reordered members. Exercise a truncated archive, missing table and schema mismatch. Confirm the destination is untouched and run-owned scratch is reclaimed.

### 5. Project the Discoveri catalog in set-based SQL

1. Select songs from recordings so a recording with zero tracks survives. Select albums by release-group primary type Album or EP. Select artists, including those without a matching release in full mode. Keep MBIDs as public identities. Join ordered artist-credit positions, credited spellings and join phrases, aliases, and subtype with the existing Unknown fallback. In subset mode select by the original allowlist, then include artists needed to resolve selected credits. Report missing listed MBIDs. A collaborator's unrelated recordings stay outside that selection. [Scope rules](../project_context/decisions/0009-catalog-import-scope.md)
2. Compute artwork separately from eligibility. Follow each recording's tracks through medium to release, including singles, pregaps and data tracks. Derive the release date across applicable country and unknown-country events. Match the JSON worker's ordering across official status, known partial dates, missing dates, and release MBID. A recording without a release gets no artwork reference. [Artwork decision](../project_context/decisions/0015-release-artwork.md) · [JSON reference behavior](../services/catalog-worker/src/catalog_worker/normalization.py)
3. **Exit check.** Compare both modes against checkpoint 1's expected rows and JSON output, keyed by entity type and MBID. Check credit order, aliases, artwork, unique identities, unresolved references and counts. Include ties on status/date, a non-Latin alias and a collaborator credited twice. Explain any source difference with a concrete row before changing an expectation.

### 6. Publish through the existing ingestion contract

1. Use a direct session holding the import lock from `ingestion.begin_run` through publication. The published-input key already includes snapshot, mode, scope and pipeline. Use a namespaced pipeline version such as `relational-core/1` and keep provenance in the manifest. A published replay exits before archive access, including after rollback. A new attempt starts from its pinned metadata. [Initial migration](../supabase/migrations/20261127000400_initial_catalog.sql) · [Existing coordinator](../services/catalog-worker/src/catalog_worker/publication.py)
2. Stream bounded batches from scratch, with artists before rows referring to them. Use the session-local typed stage and guarded merge. Keep each batch's copy and merge in one transaction. Invoke `ingestion.prepare` with per-group counts, then `ingestion.publish`. Log phase, generation, counts, elapsed time, and on failure the table/member, row or MBID when available, and sanitized SQLSTATE. Use the separate maintenance role for expiry. [Typed load migration](../supabase/migrations/20261129000100_catalog_copy_load.sql) · [Operations standard](../standards/quality/operations.md)
3. **Exit check.** Publish A, interrupt B, verify A through anonymous RPC, retry and publish B, then roll back. Verify replay with the archive unavailable, including a lost publish acknowledgment. Test competing importers, stale candidates, an empty group, and comparable count drops of exactly and greater than 20%. Exercise 48-hour retention/expiry and denied public writes. On a **disposable shared destination**, test JSON and relational identity collisions and the ledger's timestamp freshness check. Distinct export timestamps alone do not establish equivalent upstream content. Record any unresolved cross-format ordering as a production cutover blocker.

### 7. Deliver a one-command local workflow and suspended cloud Jobs

1. Add composed tasks `relational:refresh:full` and `relational:refresh:subset` near the top of the Taskfile. Each provisions or reuses its own destination, migrations, image and kind workload, starts one Job, and prints progress and a copyable stop command. Supply scoped status/logs, stop, shutdown, and cleanup operations. Keep the JSON commands usable on their own. Document the first full run, a pinned restart, an offline rebuild and what consumes disk.
2. Trace the root lifecycle tasks. Cold/warm app startup should stay lightweight. Include offline relational checks in `dev:check`. Shutdown and cleanup should handle absent, stopped and running relational resources idempotently, preserving database volumes and verified caches. Review the root and service READMEs and local development plan. [Composed workflow standard](../standards/platform/local-and-images.md#maintain-composed-workflows)
3. Add separately named manifests and image verification/publishing CI. Use scoped credentials, a non-root worker, job-owned GKE scratch, bounded runtime/retries, and finished-Job cleanup. Ensure scratch PostgreSQL readiness and termination allow the Job to finish even on worker failure. Retain the weekly Sunday 03:00 America/Denver schedule, suspended in cloud overlays. Document migration ordering, separate expiry, logs, capacity and digest promotion in the runbook.
4. **Exit check.** On disposable kind, invoke both composed tasks with fixtures, stop and resume a download across Job replacement, and rebuild an empty destination offline. Run the JSON integration suites and affected lifecycle tasks with both stacks present and with the relational stack absent. Verify preserved databases/cache markers, Job completion, and both cloud overlays by server dry-run. Record actual cloud disk reclamation at checkpoint 9.

### 8. Compare private candidate index builds with the baseline

1. Keep checkpoint 6 as the control. On a separate copy of the relational destination, partition the search documents, search keys and short-prefix winners by generation. Load detached candidate tables first, bulk-build the document full-text and trigram GIN indexes, build matching supporting indexes and constraints, analyze, validate and attach. Keep the existing publication lock and pointer switch. Keep experiment SQL local to the prototype. [PostgreSQL partition attachment](https://www.postgresql.org/docs/17/ddl-partitioning.html)
2. Verify the readiness checks in `ingestion.prepare` cover the actual child indexes, foreign keys and bounds. Verify the reader prunes to the active generation, and expiry removes only eligible partitions. Measure attach locks and failure cleanup with an active and a retained generation present.
3. **Exit check.** Compare fingerprints and ranked RPC responses before and after attachment and rollback. Record timing including index builds and attachment, total WAL, peak disk, and concurrent read latency. A completed experiment may favor the baseline. Keep the preferred implementation and the evidence distinguishable.

### 9. Rehearse, compare and hand off

1. Use the same representative cohort, equivalent source facts, hardware, database version, query mix and index strategy for a JSON-versus-relational comparison. Compare the two index strategies separately. Alternate repeated trials and report medians and spread. For warm trials reuse verified archives and a fresh destination candidate so replay cannot masquerade as a fast import. For cold trials use an isolated empty cache. Record phase times from resolution to publication, compressed bytes, CPU, memory, peak scratch/destination disk, WAL and estimated cost per successful refresh.
2. Fingerprint entities, credits, search documents, keys and prefix winners in stable order. Replay contract queries. With active and retained generations, measure client-observed p95 at 20 concurrent users, steady and during an actual import including index preparation and publication. Require at most 300 ms in each condition, preferably below 200 ms. Report errors and trial overlap. [Acceptance plan and benchmark entry point](acceptance.md)
3. **Exit check.** Write a reproducible report under `tests/performance/`, identifying exactly what the sample proves. Rehearse a full weekly import on isolated staging when provisioned, inspect peak disk at rotation and build, verify scratch reclamation after success and failure, and time rollback. Record local and hosted results separately. If staging is unavailable, finish the local report and mark this checkpoint Partial with the staging command and prerequisites. Finish with a recommendation on adoption, cost and remaining risks. Enabling a production publisher requires a separate decision and a single scheduled writer per destination.
