# Local Supabase

The initial migration creates the private MusicBrainz catalog and exposes `public.search_catalog_v1` for globally ranked search. Search validates the JSON arguments and reads prepared documents from a single published generation. The checked-in seed contains one official edition of each of the 24 requested albums and 10 related picks. It includes 34 release groups, 34 releases, 436 recordings and 56 credited artists. The seed identifies the source editions by MusicBrainz release MBID and includes the 15-track deluxe edition of *Violator*. Album results link to release groups. [Search contract](../contracts/search/README.md) · [MusicBrainz data license](https://musicbrainz.org/doc/MusicBrainz_Database)

Run these commands from the repository root. First initialization applies migrations and loads the configured [MusicBrainz seed](seed.sql). A later start reuses the stored database and applies pending migrations. [Local development workflows](../project_plan/local-development.md#local-development-workflows)

```sh
task dev:backend
task relational:integration
```

| Task | When to use it |
|---|---|
| `supabase:status` | Get the local API URL and publishable key for Flutter, the Studio URL, or the database URL for the worker. |
| `supabase:migrate` | Apply pending migrations to a running local stack while keeping the catalog data. |
| `supabase:reset` | **Erase the local database**, replay migrations and reload the checked-in seed. Use this only when local data, including imported snapshots, can be discarded. |
| `supabase:clear` | **Erase the local database**, replay migrations and leave the catalog empty. Use this to test an import into a fresh catalog. |
| `supabase:stop` | Stop the stack and retain its volumes for the next start. |

Run `task supabase:clear` from the repository root with local Supabase running. Search returns an empty list until a generation is published. Run `task supabase:reset` when you intend to replace the local catalog with the seed.

Run `task relational:refresh:full` to import the full MusicBrainz catalog into this project. The worker publishes after validation. The Flutter development run tasks read the API URL and publishable key from the same project. [Import instructions](../services/catalog-relational-worker/README.md) · [Client setup](../apps/client/README.md)

The tasks select the pinned Supabase CLI through mise. For a CLI command outside the Taskfile, use `mise exec -- supabase <args>` from the repository root.

Flutter uses `search_catalog_v2`, which adds artist/title, phrase, proximity, and typo ranking for prepared generations through the same request and response shape. The text-quality migration reuses ranking revision 1 and its indexes. On a populated stack with no selected ranking revision, v2 serves the v1 order. `search_catalog_v1` remains available to earlier clients. [Search contract](../contracts/search/README.md)

The weekly worker publishes release facts with new generations. For the existing active catalog, `task relational:backfill-release-context` prepares and automatically selects the completed ranking data. Use the guarded maintenance selector for manual recovery or rollback. [Local backfill runbook](../docs/runbooks/relational-catalog-refresh.md#backfill-release-context-for-the-active-local-catalog)

The canonical search migration indexes the existing name keys, edition mappings and album credits. Apply it with `task supabase:migrate` when the relational worker is idle, then check v2 search against the active generation. The existing ranking documents and selected release context supply the data for the new ordering. [Canonical results decision](../project_context/decisions/0039-search-canonical-results.md)

`task relational:integration` runs publication, rollback, seed-specific SQL and anonymous HTTP smoke tests on disposable Supabase projects. The SQL tests expect seed generation 1 and create a synthetic second generation in a rolled-back transaction. The HTTP smoke test checks ranked search and that the catalog schema is private.

## Preview selection inference

1. Start the local stack with `task dev:backend`.
2. Copy `supabase/functions/.env.example` to the ignored `supabase/functions/.env.local`. Supply your server-only `OPENAI_API_KEY` and an `OPENAI_INFERENCE_MODEL` that your OpenAI project can call through the Responses API. Missing settings leave inference unavailable.
3. Run `task supabase:serve:inference` in a dedicated terminal. In another terminal, run `task client:run:web`, add at least one search result to the bucket, and tap **Analyze selection**. Quit the serve task with Ctrl+C when finished.

The function accepts anonymous calls. Any caller that can reach a configured endpoint can trigger a billed OpenAI request.

Use Node.js with native TypeScript support to exercise the handler with fixture responses via `node --test supabase/functions/selection-inference-v1/handler.test.ts`. [Inference contract](../contracts/selection-inference/README.md)

## Initial database baseline

The [initial migration](migrations/20261127000400_initial_catalog.sql) is for an empty Supabase database. It defines the catalog, prepared search data, ingestion procedures and grants. The seed and snapshot worker build prefix winners with the search documents.

Apply pending migrations with `task supabase:migrate`. The importer uses typed COPY and builds search data in resumable transactions. [Catalog ingestion](../project_plan/catalog.md)

Apply the release-group artwork migration before deploying the updated importer. Search looks up the optional group ID while returning the ranked results. Earlier generations can keep serving their edition IDs, and new generations import the mapping before publication.

For a local stack created from the previous migration history, export any data you want to keep and use `task supabase:reset` when the database can be discarded. Provision a fresh Supabase project for rollout of this baseline. The migration creates the schema directly, so it cannot be applied over an existing Discoveri catalog. [Baseline decision](../project_context/decisions/0018-initial-database-baseline.md)
