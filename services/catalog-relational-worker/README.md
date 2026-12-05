# MusicBrainz core relational importer

Use this worker to import MusicBrainz's weekly core relational export into the Supabase project serving search for the target environment. It verifies the archive, streams selected tables into job-owned PostgreSQL, projects songs, albums/EPs, and artists in SQL, then publishes through the standard catalog ingestion functions. See the [source contract](SOURCE.md) and [catalog publication plan](../../project_plan/catalog.md).

## Run locally

Install the pinned tools and prepare Colima once, following the [local setup guide](../../project_plan/local-development.md). From the repository root, run the full import or the artist subset.

```sh
task relational:refresh:full
task relational:refresh:subset
```

Each command starts or reuses the development Supabase project and the import kind cluster, builds the image, and starts one Job. The local API listens on port 54321. The Job prints its log command and emits download progress, source table counts, phase timings and the published generation ID. Subset mode still reads the complete archive and, on publication, switches search to the scoped catalog. Use the disposable integration workflow for fixture imports. Use `task supabase:status` for API connection details.

Use `task relational:status` to list Jobs and `task relational:logs -- JOB_NAME` to follow a selected Job. Cancel one using `task relational:stop -- JOB_NAME`. Re-run with the same date and mode to resume the transfer, or rebuild later from a date already cached.

```sh
task relational:refresh:full -- --snapshot 20261128-002205
task relational:refresh:full -- --offline 20261128-002205
task relational:shutdown
```

The local worker inherits DNS from the kind node because it connects directly to MusicBrainz and the Docker gateway. [Kubernetes pod DNS policy](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/#pods-dns-policy)

The Git-ignored cache at `.local/musicbrainz-core/` retains the latest verified archive and any partial replacement bytes. `task relational:shutdown` removes the worker cluster and its Jobs. `task dev:shutdown` also stops local Supabase and preserves its volumes. Run `task relational:expire` to expire eligible generations using the separate maintenance login. A repeated published input returns the original generation before opening the archive. To rehearse a rebuild, use the disposable integration task.

Check Docker VM and host disk headroom before a full import. Allow for the compressed archive and temporary PostgreSQL tables, sort files and indexes. The destination also needs space for the new candidate alongside the active and retained catalogs. Full-scale sizing is pending.

The worker image streams the verified archive through lbzip2 with two decoder threads. A direct host invocation falls back to Python's bzip2 decoder if lbzip2 is absent. Check the `archive_decoder` event for the selected decoder and thread count. [Decoder benchmark](https://github.com/greenwaltc/discoveri/blob/23cbd88/tests/performance/2026-11-28-relational-throughput.md#parallel-bzip2-decoder)

The scratch loader validates the track field count and stores the recording and medium IDs used for artwork. Full imports aggregate aliases by entity once. The worker relays PostgreSQL COPY blocks to Supabase by source ID range. Each batch merges in its own transaction, and the `group_loaded` event reports the range count and transferred bytes. [Throughput report](https://github.com/greenwaltc/discoveri/blob/23cbd88/tests/performance/2026-11-28-relational-throughput.md)

The recovered worker uses source editions and track memberships to derive official-release and artwork context. Its historical projection publishes entities, credits and that derived context. Use the pinned core source when a later operation needs edition or track rows that the serving generation lacks.

Apply the current Supabase migrations before starting the worker. The importer transfers one group mapping per chosen artwork edition. The mapping is scoped to the candidate and published with it. Existing recording COPY receipts keep their original format. [Artwork decision](https://github.com/greenwaltc/discoveri/blob/23cbd88/project_context/decisions/0033-release-group-artwork.md)

## Verify and operate

A loaded candidate stays private during preparation. `task relational:status` reports the active generation, its selected ranking revision and durable progress even after its Job is removed. A regular refresh resumes a matching sealed candidate. To recover an older candidate, pin the signed cached snapshot and its generation.

During `ranking_fields`, `ranking_progress` reports the prepared-field revision, current entity group, last committed MBID and document counts. A retry on the same sealed candidate resumes from that record. The migration adds the preparation tables and indexes. Imports populate them in bounded steps.

Imports derive official recording and release-group membership from all source editions, and recording version flags from stored titles and aliases. Official facts and their verified range receipts commit together. Completed release context and ranked fields publish with the catalog pointer. The explicit `task relational:backfill-release-context` uses the same projection, selects the completed ranking revision for the pinned active generation, and verifies selection. Apply the activation migration before running the updated backfill worker. [Operator runbook](../../docs/runbooks/relational-catalog-refresh.md#restore-release-context-for-an-existing-generation)

~~~sh
task relational:inspect -- --generation GENERATION_ID --offline SNAPSHOT_ID
task relational:recover -- --generation GENERATION_ID --offline SNAPSHOT_ID
~~~

Use IDs from the status output. Recovery compares an older candidate with the verified projection before reusing it. For a fully loaded legacy candidate, an operator with independent counts can adopt it without replaying the archive. Supply the counts for artists, albums and EPs, and recordings, in that order.

~~~sh
task relational:adopt -- --generation GENERATION_ID --offline SNAPSHOT_ID --counts ARTISTS ALBUMS SONGS
~~~

Adoption validates the signed manifest against the ledger, counts committed entities, and checks the stored order and display text of credits. Its audit entry identifies those checks. It provides less evidence than a full comparison of titles, aliases and artwork. The command continues through search preparation and publication. While the credit scan runs, `adoption_progress` events report checked rows and expected totals for albums/EPs and recordings. The worker emits a final event when it starts counting committed entities. Follow those events with `task relational:logs -- JOB_NAME`. Use `task relational:status` to see how long the adoption query has been running and what the database is waiting for.

New runs store COPY receipts before proceeding to the next range. Retry the same pinned snapshot using the existing refresh task for that mode. If the last COPY committed, the worker can seal from receipts without opening the archive. Otherwise it recreates scratch and transfers only outstanding ranges. `task relational:status` reports committed rows and the next source ID for each group. The local full and recovery tasks check provisional Colima memory and disk headroom. During preparation the local worker stops at a committed range if available VM memory drops below its reserve. Free resources and retry the same input. [Resumable preparation](https://github.com/greenwaltc/discoveri/blob/23cbd88/project_context/decisions/0029-resumable-relational-preparation.md)


The [throughput report](https://github.com/greenwaltc/discoveri/blob/23cbd88/tests/performance/2026-11-28-relational-throughput.md) records the control and experiments. Earlier checkpoint details live in the [historical project evidence](https://github.com/greenwaltc/discoveri/blob/23cbd88/project_context/EVIDENCE.md).

```sh
task relational:check
task relational:integration
task relational:integration -- --kind
```

The integration runs use disposable destinations and two dated fixtures with checked-in expected results. The kind run also exercises the Kubernetes job and local shutdown. [Local refresh runbook](../../docs/runbooks/relational-catalog-refresh.md)
