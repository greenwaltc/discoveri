# Local development

## Install the project CLIs

Install [mise](https://mise.jdx.dev/) and run `task tools:install` or `mise install --locked` for pinned project tools. Use the Flutter version in the [client guide](../apps/client/README.md). If Task is installed under mise only, run `mise exec -- task <name>`.

## Local development workflows

| Workflow | Commands |
|---|---|
| First app launch | `task dev:cold-start` installs tools, resolves Flutter packages, and launches the app. With no local config, file override, or complete Supabase environment configuration, it starts local Supabase and generates the default file. |
| Repeat launch | `task dev:warm-start` opens Chrome or uses the provided `PLATFORM` and `DEVICE`. |
| Verification | `task dev:check` runs the launcher and Flutter checks. |
| Cleanup | Quit Flutter and use `task dev:cleanup` to delete generated Flutter output. |
| Catalog inspection | Use `task supabase:start` and `task supabase:status` if you need the catalog. Stop it with `task supabase:stop`. |
| PostgreSQL search verification | Run `task contracts:search:check` and `task search:integration`. The integration task uses disposable Supabase projects on the local Docker engine. [Search contract](../contracts/search/README.md) |
| Core catalog refresh | Run `task relational:integration` for a disposable rehearsal. Use the local refresh runbook to load a pinned snapshot into the development database. `task dev:shutdown` stops the worker and database and keeps their data. [Refresh runbook](../docs/runbooks/relational-catalog-refresh.md) |
| Selection inference preview | Use `task supabase:serve:inference` with the local function environment. Stop it with Ctrl+C. [Setup](../supabase/README.md#preview-selection-inference) |

[Public search settings](../apps/client/README.md#run-and-check) · [Android devices](../apps/client/guides/android-device.md) · [iPhone devices](../apps/client/guides/ios-device.md) · [Supabase baseline](../supabase/README.md)

## Local configuration inventory

Use ignored files locally and runtime injection in production.

| Needed for | Setting | Where to get it | Where to provide it |
|---|---|---|---|
| Flutter MusicBrainz search and debug inference | `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` | Use the selected project’s API URL and publishable key. Cold start can read both from local Supabase. | Export both for the target project. Repo-root `.local/supabase-flutter.json` supplies fallback values. On the standard Android emulator use `10.0.2.2` to reach the host. [Client setup and overrides](../apps/client/README.md#run-and-check) |
| Selection inference | `OPENAI_API_KEY` | An API key from an OpenAI project with Responses API access. This workspace keeps its raw key in `.local/openai/api_discoveri_dev_secret_key`. [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart) | Set it in the ignored `supabase/functions/.env.local` read by the local Edge Function. The key belongs to the function runtime and never enters Flutter’s build inputs. |
| Selection inference | `OPENAI_INFERENCE_MODEL` | A Responses API model ID available to the same OpenAI project. This local setup uses `gpt-6-luna`. [Model reference](https://developers.openai.com/api/docs/models/gpt-6-luna) | In the same Edge Function environment file. Function requires both OpenAI settings. |
| Selection inference | `OPENAI_REASONING_EFFORT` | Optional. Defaults to `none`. Select an effort supported by `OPENAI_INFERENCE_MODEL`. [OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning#reasoning-effort) | In the same Edge Function environment file. Function sends it as `reasoning.effort`. |
| Core catalog worker and maintenance | `RELATIONAL_DATABASE_URL` | Local task creates separate destination logins scoped to `catalog_worker` and `catalog_maintenance`. | The task injects each direct PostgreSQL URL from its own kind Secret. Worker and maintenance processes read the setting at startup. [Worker setup](../services/catalog-relational-worker/README.md) |
| Log environment field | `DEPLOYMENT_ENVIRONMENT` | Optional label. Defaults to `development` when unset. | Supply it at the Flutter, Edge Function or worker entry point for the component whose logs need the label. |

[Flutter precedence and recompilation](../apps/client/README.md#run-and-check) · [Function environment override and restart](../supabase/README.md#preview-selection-inference)

Preserve runtime setting names and keep secrets at their consuming component’s boundary. Fixture checks need no third-party credentials. [Supabase runtime secrets](https://supabase.com/docs/guides/functions/secrets)
