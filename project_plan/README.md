# Discoveri project plan overview

Discoveri gives a listener one search box on the web, iOS, and Android. Typing an artist or title shows matches in one list, with the type in each row’s subtitle. Matches can be songs, albums, EPs, or artists. Listeners can collect results across searches, remove them from their selection, or open a match’s MusicBrainz page without an account.

The [Elasticsearch music search roadmap](elasticsearch-roadmap.md) lays out the milestones for a greenfield search experiment, from defining relevance to testing a full-catalog pilot in Flutter.

The diagram follows a search from the Flutter app to the catalog and shows how new music reaches that catalog each week. Use the component directory below to find the plan for a particular part, or follow the suggested build order for the first end-to-end implementation. Paths and commands describe the planned monorepo.

## Two paths through the system

```mermaid
flowchart LR
    Input["Flutter search box"] -->|HTTPS| RPC["Supabase Data API<br/>search_catalog_v2"]
    RPC -->|reads| Active["Active catalog generation<br/>and indexed search documents"]
    Source["MusicBrainz core snapshot"] --> Worker["Weekly Python import job"]
    Worker -->|bulk load| Next["Private candidate generation"]
    Next -->|build indexes, validate, publish| Active
    Input -->|open a result| MB["MusicBrainz entity page"]
    Input -->|add or remove a result| Selection["In-memory selection"]
```

**During a search**, Flutter sends the latest query to a versioned database function over HTTPS. PostgreSQL ranks prepared documents from the active catalog and returns one globally ranked list across all three entity types. This keeps typing independent of MusicBrainz availability and bulk imports.

**During a refresh**, a Python worker reads one dated MusicBrainz snapshot and builds a replacement catalog. The database publishes it in one transaction after validation. Readers see one complete version throughout a request. Production bootstrap and weekly refresh use full mode, which automatically includes new artist MBIDs. Development supports a subset and an explicit [full local import](../services/catalog-relational-worker/README.md#run-locally). Routine tests use fixtures.

## Where each component lives

| Component plan | Planned code location | Interface other components use |
|---|---|---|
| [Flutter client](flutter-client.md) | `apps/client/` | Dart search repository, result list, selection, entity links |
| [Search and RPC](search.md) | `supabase/migrations/`, `contracts/search/` | Versioned public search function and candidate index builder |
| [Ranking implementation guides](search.md#implementing-the-ranking-changes) | Search RPC, relational worker and Flutter repository | Three planned v2 signals and a separate ListenBrainz feasibility outline |
| [Catalog database](catalog.md) | `supabase/migrations/`, `supabase/tests/` | Generation-scoped writes, validation, publication and rollback |
| [Snapshot importer](../services/catalog-relational-worker/README.md) | `services/catalog-relational-worker/` | Weekly core snapshot importer and catalog publication |
| [Relational import benchmarks](../tests/performance/2026-11-28-relational-throughput.md) | `services/catalog-relational-worker/`, `tests/performance/` | Five measured improvements from archive decoding through search preparation and expiry |
| [Relational publication and recovery](../docs/runbooks/relational-catalog-refresh.md) | Relational worker, destination PostgreSQL and iPhone launcher | Recover a loaded candidate, bound search preparation memory and verify the published catalog from the phone |
| [Local development](local-development.md) | `Taskfile.yml`, `scripts/`, `infrastructure/local/`, `supabase/config.toml` | Shared development and verification commands |
| [Cloud infrastructure](cloud-infrastructure.md) | `infrastructure/gcp/` | GKE cluster, workload identities and environment configuration |
| [Build and delivery](delivery.md) | `.github/workflows/`, `deploy/kubernetes/`, `deploy/argocd/` | Docker images, migrations, manifests and mobile releases |
| [Acceptance and benchmarks](acceptance.md) | `tests/fixtures/`, `tests/integration/`, `tests/performance/` | Repeatable fixtures, expected matches, and measured release evidence |

The application uses a web client image and a relational importer image. The importer publishes in the Supabase project serving search for that environment. GKE hosts the web build and runs import Jobs. Mobile builds go to internal distribution. Managed Supabase serves search and stores the catalog outside the cluster. Supabase Auth is reserved for future account features.

## Suggested build order

1. **Agree on examples.** Check in small source fixtures and expected RPC responses. Develop the Flutter screen against a fake repository, the SQL function against a seeded catalog, and the Python reader against the source fixtures.
2. **Connect one search end to end.** Import a fixture, publish its generation, call the RPC as a public client and open a result. Repeat with a changed snapshot and a failed import.
3. **Rehearse delivery.** Build both images, apply migrations and run the fixture job in local Kubernetes. Exercise the same release in CI, then deploy it to staging.
4. **Measure before expanding.** Benchmark the representative artist subset during normal reads and imports. Rehearse a full import and use relevance, latency, peak disk use and cost to size production and assess whether another search backend is needed.

Exact dependency versions, batch sizes, index definitions and cloud resource requests will be set using these tests. The spending policy is to minimize total cost while meeting the measured requirements. There is no fixed budget ceiling.
