# Local Supabase

The initial migration creates the private MusicBrainz catalog and exposes `public.search_catalog_v1` for globally ranked search. Search validates the JSON arguments and reads prepared documents from a single published generation. The checked-in seed contains one official edition of each of the 24 requested albums and 10 related picks. It includes 34 release groups, 34 releases, 436 recordings and 56 credited artists. The seed identifies the source editions by MusicBrainz release MBID and includes the 15-track deluxe edition of *Violator*. Album results link to release groups. [Search contract](../contracts/search/README.md) · [MusicBrainz data license](https://musicbrainz.org/doc/MusicBrainz_Database)

Run these commands from the repository root. First initialization applies migrations and loads the configured [MusicBrainz seed](seed.sql). A later start reuses the stored database and applies pending migrations. [Local development workflows](../project_plan/local-development.md#local-development-workflows)

```sh
task dev:backend
task supabase:test supabase:smoke
```

| Task | When to use it |
|---|---|
| `supabase:status` | Get the local API URL and publishable key for Flutter, the Studio URL, or the database URL for the worker. |
| `supabase:migrate` | Apply pending migrations to a running local stack while keeping the catalog data. |
| `supabase:reset` | **Erase the local database**, replay migrations and reload the checked-in seed. Use this only when local data, including imported snapshots, can be discarded. |
| `supabase:clear` | **Erase the local database**, replay migrations and leave the catalog empty. Use this to test an import into a fresh catalog. |
| `supabase:stop` | Stop the stack and retain its volumes for the next start. |

Run `task supabase:clear` from the repository root with local Supabase running. Search returns an empty list until a generation is published. Run `task supabase:reset` to reload the seed for the database and HTTP smoke tests.

To import the full MusicBrainz catalog into the dedicated local destination on port 55321, run `task relational:refresh:full`. [Import instructions](../services/catalog-relational-worker/README.md)

The Flutter development run tasks read the API URL and publishable key from this stack automatically. [Client setup](../apps/client/README.md)

The tasks select the pinned Supabase CLI through mise. For a CLI command outside the Taskfile, use `mise exec -- supabase <args>` from the repository root.

The seed-specific tests expect generation 1 to be active. The SQL tests use a synthetic second generation in a rolled-back transaction. The HTTP smoke test searches the seed with the local publishable key and checks that the catalog schema is private. Use `task relational:integration` for a disposable publication and rollback test.

## Initial database baseline

The [initial migration](migrations/20261127000400_initial_catalog.sql) is for an empty Supabase database. It defines the catalog, prepared search data, ingestion procedures and grants. The seed and snapshot worker build prefix winners with the search documents.

Apply pending migrations with `task supabase:migrate`. The importer uses typed COPY and builds search data in resumable transactions. [Catalog ingestion](../project_plan/catalog.md)

Apply the release-group artwork migration before deploying the updated importer. Search looks up the optional group ID while returning the ranked results. Earlier generations can keep serving their edition IDs, and new generations import the mapping before publication.

For a local stack created from the previous migration history, export any data you want to keep and use `task supabase:reset` when the database can be discarded. Provision a fresh Supabase project for rollout of this baseline. The migration creates the schema directly, so it cannot be applied over an existing Discoveri catalog. [Baseline decision](../project_context/decisions/0018-initial-database-baseline.md)
