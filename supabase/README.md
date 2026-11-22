# Local Supabase

The migrations create the private MusicBrainz catalog and expose `public.search_catalog_v1`. Search validates the JSON arguments and reads prepared documents from a single published generation. The checked-in seed contains one official edition of each of the 24 requested albums and 10 related picks. It includes 34 release groups, 34 releases, 436 recordings and 56 credited artists. The seed identifies the source editions by MusicBrainz release MBID and includes the 15-track deluxe edition of *Violator*. Album results link to release groups. [Search contract](../contracts/search/README.md) · [MusicBrainz data license](https://musicbrainz.org/doc/MusicBrainz_Database)

From the repository root, use the pinned toolchain and start the local Docker runtime. Reset only a disposable local database. The reset recreates PostgreSQL, replays the migrations and loads `seed.sql`. [Toolchain setup](../project_plan/local-development.md#install-the-project-clis)

```sh
mise exec -- supabase start
mise exec -- supabase db reset
mise exec -- task supabase:test supabase:smoke
```

The SQL tests use a synthetic second generation in a rolled-back transaction. The HTTP smoke test searches the real seed with the local publishable key and checks that the catalog schema is private. Use the API URL and publishable key from `mise exec -- supabase status` for client development.

The snapshot migration adds private import runs, publication, rollback, and expiry. Apply it to an existing local catalog with `mise exec -- supabase migration up`. The seed-specific tests expect generation 1 to be active. Use the worker integration task for a disposable publication and rollback test. [Worker setup](../services/catalog-worker/README.md)
