# Supabase catalog baseline

The [single baseline migration](migrations/20261201000000_initial_catalog.sql) defines the private MusicBrainz catalog and retains existing tables, constraints, indexes, and data privileges. It retires the legacy search and worker routines by name. The baseline uses the indexes already present on the populated catalog. The populated local `discoveri` database holds the MusicBrainz source for the representative search subset. Pin reads to a specific generation so records and credits refer to the same snapshot. [Catalog plan](../project_plan/catalog.md)

## Start and inspect

Use `task supabase:start` to start the local stack, `task supabase:status` to locate Studio or PostgreSQL, and `task supabase:stop` to stop the stack with its volumes intact. A fresh database can load the [development seed](seed.sql) with editions, credits, and recordings. Flutter searches the Spotify catalog.

## Migration history

The populated local `discoveri` database has baseline version `20261201000000` applied. Its 15 previous history rows were replaced in the same transaction as the baseline. `task supabase:migrate` applies later pending migrations.

For another database with the retired migration history, confirm its identity and compare the catalog schema with the baseline. Pause any legacy writers and back up its migration history. Rehearse the migration on a disposable copy, then apply the baseline and replace only the retired ledger entries in a transaction. Check that the active generation, table and index storage, and effective privileges match before committing. Reserve database resets for disposable databases. [Supabase migration history](https://supabase.com/docs/guides/deployment/database-migrations)

## Preview selection inference

The local CLI serves `selection-inference-v1` from this checkout alongside the running Supabase stack. Run the serve command from the repository root. The gateway exposes the function while the command is running. Hosted projects use the separate deploy command. [Local function workflow](https://supabase.com/docs/guides/functions/development-environment) · [Hosted deployment](https://supabase.com/docs/guides/functions/deploy)

1. If the stack is down, run `task supabase:start`. Use `task supabase:status` to find the local API URL and publishable key.
2. Set `OPENAI_API_KEY` and `OPENAI_INFERENCE_MODEL` in the ignored `supabase/functions/.env.local`. Start with the [environment example](functions/.env.example) and obtain the values from the [configuration inventory](../project_plan/local-development.md#local-configuration-inventory). Set `INFERENCE_ENV_FILE` if you keep a separate environment file.

   `OPENAI_REASONING_EFFORT` is optional and defaults to `none` when blank or unset. The Responses API defines `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, and `max`. Choose a value supported by the selected model. GPT-6 Luna supports all of these except `minimal`. [OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning#reasoning-effort) · [GPT-6 Luna model reference](https://developers.openai.com/api/docs/models/gpt-6-luna)
3. In a dedicated terminal, serve the function.

   ```sh
   task supabase:serve:inference
   ```

   At the default local URL the endpoint is `http://127.0.0.1:54321/functions/v1/selection-inference-v1`. Keep the terminal running. Restart the serve task after changing its environment. The preview accepts anonymous requests and valid submissions can incur inference charges.
4. Add the public Supabase settings to the Flutter JSON and start a debug build. Search, add items, and open **Selected** → **Analyze selection**. Quit the function server with Ctrl+C when finished. Use `task supabase:stop` if you started the stack for this session. [Client setup](../apps/client/README.md#selection-inference-preview)

To check the local route and function configuration, send an empty selection. The function returns HTTP 400 with `invalid_selection` before calling OpenAI. HTTP 503 with `unavailable` means the API key or model is missing, or the reasoning effort is outside the API enum. The function logs invalid effort settings at startup. Adjust the host and port if your local API URL differs.

```sh
curl -i --json '{"selection":[]}' http://127.0.0.1:54321/functions/v1/selection-inference-v1
```

Run `node --test supabase/functions/selection-inference-v1/handler.test.ts` from the repository root with Node.js native TypeScript support. The tests use fake inference and HTTP responses. [Inference contract](../contracts/selection-inference/README.md)
