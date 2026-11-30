# MusicBrainz core relational importer

Use this worker to import MusicBrainz's weekly core relational export into a separate Discoveri catalog. It verifies the archive, streams selected tables into job-owned PostgreSQL, projects songs, albums/EPs, and artists in SQL, then publishes through the standard catalog ingestion functions. See the [source contract](SOURCE.md) and [catalog publication plan](../../project_plan/catalog.md).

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

The worker image streams the verified archive through lbzip2 with two decoder threads. A direct host invocation falls back to Python's bzip2 decoder if lbzip2 is absent. Check the `archive_decoder` event for the selected decoder and thread count. [Decoder benchmark](../../tests/performance/2026-11-28-relational-throughput.md#parallel-bzip2-decoder)

The scratch loader validates the track field count and stores the recording and medium IDs used for artwork. Full imports aggregate aliases by entity once. The worker relays PostgreSQL COPY blocks to Supabase by source ID range. Each batch merges in its own transaction, and the `group_loaded` event reports the range count and transferred bytes. [Throughput report](../../tests/performance/2026-11-28-relational-throughput.md)

Apply the release-group artwork migration before starting the updated worker. The importer transfers one group mapping per chosen artwork edition. The mapping is scoped to the candidate and published with it. Existing recording COPY receipts keep their original format. [Artwork decision](../../project_context/decisions/0033-release-group-artwork.md)

## Verify and operate

A loaded candidate stays private during preparation. `task relational:status` reports the active generation and durable progress even after its Job is removed. A regular refresh resumes a matching sealed candidate. To recover an older candidate, pin the signed cached snapshot and its generation.

~~~sh
task relational:inspect -- --generation 3 --offline 20261128-002205
task relational:recover -- --generation 3 --offline 20261128-002205
~~~

Use IDs from the status output. Recovery compares an older candidate with the verified projection before reusing it. For a fully loaded legacy candidate, an operator with independent counts can adopt it without replaying the archive. For the November 28 snapshot incident, the counts are artists, albums and EPs, and recordings, in that order.

~~~sh
task relational:adopt -- --generation 3 --offline 20261128-002205 --counts 3054886 2976491 41158185
~~~

Adoption validates the signed manifest against the ledger, counts committed entities, and checks the stored order and display text of credits. Its audit entry identifies those checks. It provides less evidence than a full comparison of titles, aliases and artwork. The command continues through search preparation and publication. While the credit scan runs, `adoption_progress` events report checked rows and expected totals for albums/EPs and recordings. The worker emits a final event when it starts counting committed entities. Follow those events with `task relational:logs -- JOB_NAME`. Use `task relational:status` to see how long the adoption query has been running and what the database is waiting for.

New runs store COPY receipts before proceeding to the next range. Retry the same pinned snapshot using the existing refresh task for that mode. If the last COPY committed, the worker can seal from receipts without opening the archive. Otherwise it recreates scratch and transfers only outstanding ranges. `task relational:status` reports committed rows and the next source ID for each group. The local full and recovery tasks check provisional Colima memory and disk headroom. During preparation the local worker stops at a committed range if available VM memory drops below its reserve. Free resources and retry the same input. [Resumable preparation](../../project_context/decisions/0029-resumable-relational-preparation.md)


The [throughput report](../../tests/performance/2026-11-28-relational-throughput.md) records the control and experiments. Earlier checkpoint details live in the [project evidence](../../project_context/EVIDENCE.md#exact-historical-records).

```sh
task relational:check
task relational:integration
task relational:integration -- --kind
task relational:integration -- --partitioned
```

The integration runs use disposable destinations and two dated fixtures with checked-in expected results. Pass `--partitioned` to test building GIN indexes on a private generation and `--heap-first` to test deferring all candidate indexes before attachment. The regular relational workflow uses the standard catalog migrations. See the [deployment runbook](../../docs/runbooks/relational-catalog-refresh.md) for staging.
