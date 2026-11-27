# Local Supabase

The migrations create the private MusicBrainz catalog and expose globally ranked `public.search_catalog_v2` and grouped `public.search_catalog_v1`. Search validates the JSON arguments and reads prepared documents from a single published generation. The checked-in seed contains one official edition of each of the 24 requested albums and 10 related picks. It includes 34 release groups, 34 releases, 436 recordings and 56 credited artists. The seed identifies the source editions by MusicBrainz release MBID and includes the 15-track deluxe edition of *Violator*. Album results link to release groups. [Search contract](../contracts/search/README.md) · [MusicBrainz data license](https://musicbrainz.org/doc/MusicBrainz_Database)

Start the local Docker runtime and run these commands from the repository root. First initialization applies migrations and loads the configured [MusicBrainz seed](seed.sql). A later start reuses the stored database. [Toolchain setup](../project_plan/local-development.md#install-the-project-clis)

```sh
task supabase:start
task supabase:migrate
task supabase:test supabase:smoke
```

| Task | When to use it |
|---|---|
| `supabase:status` | Get the local API URL and publishable key for Flutter, the Studio URL, or the database URL for the worker. |
| `supabase:migrate` | Apply pending migrations to a running local stack while keeping the catalog data. |
| `supabase:reset` | **Erase the local database**, replay migrations and reload the checked-in seed. Use this only when local data, including imported snapshots, can be discarded. |
| `supabase:stop` | Stop the stack and retain its volumes for the next start. |

The Flutter development run tasks read the API URL and publishable key from this stack automatically. [Client setup](../apps/client/README.md)

The tasks select the pinned Supabase CLI through mise. For a CLI command outside the Taskfile, use `mise exec -- supabase <args>` from the repository root.

The seed-specific tests expect generation 1 to be active. The SQL tests use a synthetic second generation in a rolled-back transaction. The HTTP smoke test searches the seed with the local publishable key and checks that the catalog schema is private. Use the worker integration task for a disposable publication and rollback test. [Worker setup](../services/catalog-worker/README.md)
