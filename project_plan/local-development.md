# Local development

## Install the project CLIs

Install [mise](https://mise.jdx.dev/) and run `task tools:install` or `mise install --locked` to install the pinned project tools. Use the Flutter version in the [client guide](../apps/client/README.md). If Task is installed under mise only, run `mise exec -- task <name>`.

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

Use this inventory when setting up or rotating credentials. The local stack uses the development app or project at each provider. Keep the values in ignored files. In production the server components should receive named settings from their runtime and secret store. The local files below supply those settings for development.

| Needed for | Setting | Where to get it | Where to provide it |
|---|---|---|---|
| Flutter MusicBrainz search and debug inference | `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` | Use the selected project’s API URL and publishable key. Cold start can read both from local Supabase. | Export both for the target project. Repo-root `.local/supabase-flutter.json` supplies fallback values. On the standard Android emulator use `10.0.2.2` to reach the host. [Client setup and overrides](../apps/client/README.md#run-and-check) |
| Spotify reference data collection | `client_id` and `client_secret` files | The Spotify development app used for the collector. | One raw value per file in the credentials directory you pass to the collector. This workflow uses `.local/spotify_apps/discoveri_dev`. [Collection guide](search.md#collect-spotify-web-api-results) |
| Selection inference | `OPENAI_API_KEY` | An API key from an OpenAI project with Responses API access. This workspace keeps its raw key in `.local/openai/api_discoveri_dev_secret_key`. [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart) | Set it in the ignored `supabase/functions/.env.local` read by the local Edge Function. The key belongs to the function runtime and never enters Flutter’s build inputs. |
| Selection inference | `OPENAI_INFERENCE_MODEL` | A Responses API model ID available to the same OpenAI project. This local setup uses `gpt-6-luna`. [Model reference](https://developers.openai.com/api/docs/models/gpt-6-luna) | In the same Edge Function environment file. The function requires both OpenAI settings. |
| Selection inference | `OPENAI_REASONING_EFFORT` | Optional. Defaults to `none`. Select an effort supported by `OPENAI_INFERENCE_MODEL`. [OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning#reasoning-effort) | In the same Edge Function environment file. The function sends it as `reasoning.effort`. |
| Core catalog worker and maintenance | `RELATIONAL_DATABASE_URL` | The local task creates separate destination logins scoped to `catalog_worker` and `catalog_maintenance`. | The task injects each direct PostgreSQL URL from its own kind Secret. The worker and maintenance processes read the setting at startup. [Worker setup](../services/catalog-relational-worker/README.md) |
| Log environment field | `DEPLOYMENT_ENVIRONMENT` | Optional label. Defaults to `development` when unset. | Supply it at the Flutter, Edge Function or worker entry point for the component whose logs need the label. |

Flutter build and run tasks prefer nonempty environment values over the selected file. An explicit `--dart-define-from-file` selects the fallback file ahead of `DISCOVERI_SUPABASE_DEFINES` and the default path. Individual `--dart-define` flags can override values for one invocation. Recompile Flutter after changing those values. `INFERENCE_ENV_FILE` overrides the environment file for `task supabase:serve:inference`. Restart the serve task to pick up changed function values. Checks with fixtures run without third-party credentials.

Keep the OpenAI runtime setting names when adopting a production secret store. Keep worker and inference secrets at their respective runtime boundaries. [Supabase runtime secrets](https://supabase.com/docs/guides/functions/secrets)
