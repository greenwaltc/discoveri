# Supabase catalog baseline

The [baseline migration](migrations/20261201000000_initial_catalog.sql) retains private MusicBrainz tables, constraints, indexes and data privileges. The [search RPC migration](migrations/20261204000100_restore_search_rpc.sql) restores the historical readers and seed preparation on that schema. It leaves catalog rows and the active generation in place. Pin reads to a specific generation so records and credits refer to the same snapshot. [Catalog plan](../project_plan/catalog.md) · [Search contract](../contracts/search/README.md)

## Start and inspect

Use `task supabase:start` to start the local stack, `task supabase:status` to locate Studio or PostgreSQL, and `task supabase:stop` to stop the stack with its volumes intact. A fresh database can load the [development seed](seed.sql) with editions, credits, and recordings. Flutter searches the published MusicBrainz catalog.

Run `task search:integration` to test seeded search and in-place migration of a populated baseline. The task starts and stops its own local Supabase projects.

The [relational import migration](migrations/20261204000200_restore_relational_import.sql) restores the local worker and maintenance interfaces on the retained tables. See the [refresh runbook](../docs/runbooks/relational-catalog-refresh.md) for replay, publication and rollback.

## Migration history

The populated local `discoveri` database has baseline version `20261201000000` applied. Its 15 previous history rows were replaced in one transaction with the baseline. `task supabase:migrate` applies later pending migrations.

For another database with the retired migration history, confirm its identity and compare the catalog schema with the baseline. Pause any legacy writers and back up its migration history. Rehearse the migration on a disposable copy, then apply the baseline and replace only the retired ledger entries in a transaction. Check that the active generation, table and index storage, and effective privileges match before committing. Reserve database resets for disposable databases. [Supabase migration history](https://supabase.com/docs/guides/deployment/database-migrations)

## Preview selection inference

1. Run `task supabase:start` and use `task supabase:status` for the local URL and publishable key.
2. Set `OPENAI_API_KEY` and `OPENAI_INFERENCE_MODEL` in ignored `supabase/functions/.env.local`. Override the file via `INFERENCE_ENV_FILE`. Optional `OPENAI_REASONING_EFFORT` defaults to `none`. Use a supported value, such as `medium` for GPT-6 Luna. [Example](functions/.env.example) · [Inventory](../project_plan/local-development.md#local-configuration-inventory) · [Model reference](https://developers.openai.com/api/docs/models/gpt-6-luna)
3. Run `task supabase:serve:inference` from the repo root. Keep it running and restart it after changing settings or restarting Supabase. Local gateway accepts anonymous submissions, which can incur inference charges. Hosted projects use a separate deploy command. [Local serving](https://supabase.com/docs/guides/functions/development-environment) · [Hosted deployment](https://supabase.com/docs/guides/functions/deploy)
4. Start a configured debug Flutter build. Add search results and choose **Selected** → **Recommend music** → **Get recommendations**, optionally with a direction. Stop the server with Ctrl+C and use `task supabase:stop` if you started Supabase. [Client setup](../apps/client/README.md#selection-inference-preview)

The 8,192-token budget covers reasoning and visible output. Inspect completion log `error.detail` for `output_token_limit` or `invalid_recommendations`, and `provider.http.status_code` for provider HTTP errors. [Reasoning token limits](https://developers.openai.com/api/docs/guides/reasoning)

Edit the [recommendation templates](functions/selection-inference-v1/templates/recommendations.ts) to experiment with ranking instructions or the structured response. Restart the serve task to load an edited template, then submit the same selection with and without a direction. [Request and response examples](../contracts/selection-inference/README.md)

If the app says selection inference is unavailable, send an empty selection to check the local route and function configuration without calling OpenAI. HTTP 400 with `invalid_selection` confirms the function loaded its configuration. If you get HTTP 503 with `unavailable`, first make sure the serve task is running, then check the API key, model, and reasoning effort in its environment file. Function logs invalid effort settings at startup. Adjust the host and port if your local API URL differs.

```sh
curl -i --json '{"selection":[]}' http://127.0.0.1:54321/functions/v1/selection-inference-v1
```

Run `node --test supabase/functions/selection-inference-v1/handler.test.ts` from the repo root with Node.js native TypeScript support. The tests use fake inference and HTTP responses. [Inference contract](../contracts/selection-inference/README.md)
