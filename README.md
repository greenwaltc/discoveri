# Discoveri

Search for music and build a selection across queries. Use the plus beside a result to add it, and open **Selected** to review items or remove some or all of them.

Start with the [project plan overview](project_plan/README.md) for the architecture, component guides, and build order.

Use the [project context](project_context/README.md) to see current progress and why significant architecture and implementation choices were made. [Agent instructions](AGENTS.md) give Codex chats the same starting point.

## Local development

Set up the host tools and run these tasks from the repository root. If Task is available only through mise, use `mise exec -- task <name>`. Run `task --list --sort=none` to see the lifecycle workflows first. [Toolchain setup](project_plan/local-development.md#install-the-project-clis) · [Flutter setup](apps/client/README.md)

| Task | When to use it |
|---|---|
| `task dev:cold-start` | First run or after dependency changes. Install locked tools, resolve Flutter packages and launch the app against local Supabase. |
| `task dev:warm-start` | Daily use. Start or reuse Supabase, apply pending migrations and launch Flutter. |
| `task dev:shutdown` | After quitting Flutter, remove the local import cluster and its Jobs, then stop Supabase. |
| `task dev:cleanup` | Shut down local services and clear generated Flutter build files. |
| `APP_ENV=staging task client:build:web` | Build a release web bundle using the staging client profile and shell overrides. |

Both starts open Chrome by default. Pass `PLATFORM` and `DEVICE` to run on a mobile target. Shutdown and cleanup preserve the database and MusicBrainz download cache. [Lifecycle and additional workflows](project_plan/local-development.md#local-development-workflows) · [Android](apps/client/guides/android-device.md) · [iPhone](apps/client/guides/ios-device.md)

Use the same client build workflow locally and in CI for web, Android, and iOS. [Environment profiles and build commands](apps/client/README.md#build-by-environment)

## Import the full catalog locally

Run the core MusicBrainz import in kind. The worker builds a private generation in the local `discoveri` Supabase project and publishes it for the development app on port 54321. The verified archive cache survives restarts.

```sh
task relational:refresh:full
```

The task prints a command for following Job logs. Use `task relational:status` to check publication and `task dev:warm-start` to search the active catalog. `task relational:refresh:subset` publishes a catalog limited to the development artist allowlist. Use `task relational:integration -- --kind` for a disposable fixture import. [Worker guide](services/catalog-relational-worker/README.md) · [Kubernetes runbook](docs/runbooks/relational-catalog-refresh.md)

| Directory | What belongs there |
|---|---|
| `apps/client/` | Flutter UI, Supabase adapter, platform runners, and client tests |
| `services/catalog-relational-worker/` | Core archive verification, scratch PostgreSQL projection, and catalog publication. [Worker guide](services/catalog-relational-worker/README.md) |
| [`supabase/`](supabase/README.md) | Local database setup, MusicBrainz seed, search RPC, and database tests |
| [`contracts/search/`](contracts/search/README.md) | YAML schemas and examples for the public search RPC, plus the validation command |
| `infrastructure/` | Local tooling configuration and Pulumi infrastructure on GCP |
| `deploy/` | Shared Kubernetes manifests, environment overlays, and Argo CD configuration |
| `.github/workflows/` | CI, image publication, environment promotion, and mobile releases |
| `scripts/` | Developer, CI, and import commands |
| `tests/` | Shared MusicBrainz fixtures, integration tests, and benchmarks |
| `project_context/` | Current status and decision history |
| `docs/runbooks/` | Operational runbooks |

The scaffold uses `.gitkeep` files so empty directories can be tracked in Git. See the [development standards](standards/README.md) as you start adding code.
