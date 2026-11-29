# Discoveri

Start with the [project plan overview](project_plan/README.md) for the architecture, component guides, and build order.

Use the [project context](project_context/README.md) to see current progress and why significant architecture and implementation choices were made. [Agent instructions](AGENTS.md) give Codex chats the same starting point.

## Local development

Set up the host tools and run these tasks from the repository root. If Task is available only through mise, use `mise exec -- task <name>`. Run `task --list --sort=none` to see the lifecycle workflows first. [Toolchain setup](project_plan/local-development.md#install-the-project-clis) · [Flutter setup](apps/client/README.md)

| Task | When to use it |
|---|---|
| `task dev:cold-start` | First run or after dependency changes. Install locked tools, resolve Flutter packages and launch the app against local Supabase. |
| `task dev:warm-start` | Daily use. Start or reuse Supabase, apply pending migrations and launch Flutter. |
| `task dev:shutdown` | After quitting Flutter, stop local Supabase projects and remove disposable import clusters, including their active Jobs. |
| `task dev:cleanup` | Shut down local services and clear generated Flutter build files. |

Both starts open Chrome by default. Pass `PLATFORM` and `DEVICE` to run on a mobile target. Shutdown and cleanup preserve the database and MusicBrainz download cache. [Lifecycle and additional workflows](project_plan/local-development.md#local-development-workflows) · [Android](apps/client/guides/android-device.md) · [iPhone](apps/client/guides/ios-device.md)

## Import the full catalog locally

Run this command to prepare the worker and import every eligible artist in kind. The local cache survives restarts.

```sh
task dev:import:full
```

The refresh command prints a log command you can run in a second terminal to watch each archive download. For disk requirements, offline replays and recovery, see [Run a full MusicBrainz import locally](services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally). For deployment, see the [GKE refresh runbook](docs/runbooks/catalog-refresh.md).

Use `task relational:refresh:full` for the independent MusicBrainz core importer and its dedicated local Supabase stack. [Relational importer guide](services/catalog-relational-worker/README.md)

| Directory | What belongs there |
|---|---|
| `apps/client/` | Flutter UI, Supabase adapter, platform runners, and client tests |
| `services/catalog-worker/` | Python MusicBrainz JSON snapshot importer, worker image, and recovery commands. [Worker setup](services/catalog-worker/README.md) |
| `services/catalog-relational-worker/` | Core archive verification, scratch PostgreSQL projection, and independent import. [Worker guide](services/catalog-relational-worker/README.md) |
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
