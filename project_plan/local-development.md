# Local development

## Install the project CLIs

Install [mise](https://mise.jdx.dev/) and run `task tools:install` or `mise install --locked` to install the pinned project tools. Use the Flutter version in the [client guide](../apps/client/README.md). If Task is installed under mise only, run `mise exec -- task <name>`.

## Local development workflows

| Workflow | Commands |
|---|---|
| First app launch | `task dev:cold-start` installs tools, resolves Flutter packages, and launches the app. Live Spotify search uses the local credentials file. |
| Repeat launch | `task dev:warm-start` opens Chrome or uses the provided `PLATFORM` and `DEVICE`. |
| Verification | `task dev:check` runs the launcher and Flutter checks. |
| Cleanup | Quit Flutter and use `task dev:cleanup` to delete generated Flutter output. |
| Catalog inspection | Use `task supabase:start` and `task supabase:status` if you need the catalog. Stop it with `task supabase:stop`. |

[Spotify credentials](../apps/client/README.md#run-and-check) · [Android devices](../apps/client/guides/android-device.md) · [iPhone devices](../apps/client/guides/ios-device.md) · [Supabase baseline](../supabase/README.md)
