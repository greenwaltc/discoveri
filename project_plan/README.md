# Discoveri project plan overview

Discoveri gives a listener one search box on the web, iOS, and Android. Typing an artist or title shows matches in one list, with the type in each row’s subtitle. Matches can be songs, albums, EPs, or artists. Selecting a match opens its MusicBrainz page. A listener can search without an account.

The diagram follows a search from the Flutter app to the catalog and shows how new music reaches that catalog each week. Use the component directory below to find the plan for a particular part, or follow the suggested build order for the first end-to-end implementation. Paths and commands describe the planned monorepo.

## Two paths through the system

```mermaid
flowchart LR
    Input["Flutter search box"] -->|HTTPS| RPC["Supabase Data API<br/>search_catalog_v1"]
    RPC -->|reads| Active["Active catalog generation<br/>and indexed search documents"]
    Source["MusicBrainz JSON snapshot"] --> Worker["Weekly Python import job"]
    Worker -->|bulk load| Next["Private candidate generation"]
    Next -->|build indexes, validate, publish| Active
    Input -->|select a result| MB["MusicBrainz entity page"]
```

**During a search**, Flutter sends the latest query to a versioned database function over HTTPS. PostgreSQL ranks prepared documents from the active catalog and returns one globally ranked list across all three entity types. This keeps typing independent of MusicBrainz availability and bulk imports.

**During a refresh**, a Python worker reads one dated MusicBrainz snapshot and builds a replacement catalog. The database publishes it in one transaction after validation. Readers see one complete version throughout a request. Production bootstrap and weekly refresh use full mode, which automatically includes new artist MBIDs. Development supports a subset and an explicit [full local import](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally). Routine tests use fixtures.

## Where each component lives

| Component plan | Planned code location | Interface other components use |
|---|---|---|
| [Flutter client](flutter-client.md) | `apps/client/` | Dart search repository, result list, entity links |
| [Search and RPC](search.md) | `supabase/migrations/`, `contracts/search/` | Versioned public search function and candidate index builder |
| [Catalog database](catalog.md) | `supabase/migrations/`, `supabase/tests/` | Generation-scoped writes, validation, publication and rollback |
| [Snapshot importer](snapshot-worker.md) | `services/catalog-worker/` | One Python CLI and container for initial and scheduled imports |
| [Core relational import checkpoints](relational-snapshot-import.md) | `services/catalog-relational-worker/` | Independent weekly importer targeting the catalog publication contract in an isolated database |
| [Relational import throughput checkpoints](relational-import-throughput.md) | `services/catalog-relational-worker/`, `tests/performance/` | Five measured improvements from archive decoding through search preparation and expiry |
| [Relational publication recovery checkpoints](relational-publication-recovery.md) | Relational worker, destination PostgreSQL and iPhone launcher | Recover a loaded candidate, bound search preparation memory and verify the published catalog from the phone |
| [Local development](local-development.md) | `Taskfile.yml`, `scripts/`, `infrastructure/local/`, `supabase/config.toml` | Shared development and verification commands |
| [Cloud infrastructure](cloud-infrastructure.md) | `infrastructure/gcp/` | GKE cluster, workload identities and environment configuration |
| [Build and delivery](delivery.md) | `.github/workflows/`, `deploy/kubernetes/`, `deploy/argocd/` | Docker images, migrations, manifests and mobile releases |
| [Acceptance and benchmarks](acceptance.md) | `tests/fixtures/`, `tests/integration/`, `tests/performance/` | Repeatable fixtures, expected matches, and measured release evidence |

The current application images are the web client and JSON importer. The relational prototype has its own worker image and destination. GKE hosts the web build and runs import Jobs. Mobile builds go to internal distribution. Managed Supabase serves search and stores the catalog outside the cluster. Supabase Auth is reserved for future account features.

## Suggested build order

1. **Agree on examples.** Check in small source fixtures and expected RPC responses. Develop the Flutter screen against a fake repository, the SQL function against a seeded catalog, and the Python reader against the source fixtures.
2. **Connect one search end to end.** Import a fixture, publish its generation, call the RPC as a public client and open a result. Repeat with a changed snapshot and a failed import.
3. **Rehearse delivery.** Build both images, apply migrations and run the fixture job in local Kubernetes. Exercise the same release in CI, then deploy it to staging.
4. **Measure before expanding.** Benchmark the representative artist subset during normal reads and imports. Rehearse a full import and use relevance, latency, peak disk use and cost to size production and assess whether another search backend is needed.

Exact dependency versions, batch sizes, index definitions and cloud resource requests will be set using these tests. The spending policy is to minimize total cost while meeting the measured requirements. There is no fixed budget ceiling.
