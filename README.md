# Discoveri

Start with the [project plan overview](project_plan/README.md) for the architecture, component guides, and build order.

Use the [project context](project_context/README.md) to see current progress and why significant architecture and implementation choices were made. [Agent instructions](AGENTS.md) give Codex chats the same starting point.

Set up the pinned project CLIs on your host, then run `task --list` from the repository root to see the available commands. If Task is available only through mise, run `mise exec -- task --list`. The tasks select their tools through mise without shell activation. [Toolchain setup](project_plan/local-development.md#install-the-project-clis) · [Flutter setup](apps/client/README.md)

Use the Flutter run task to search the seeded local catalog on a phone over USB or Wi-Fi. Follow the guide for your device. [Physical Android](apps/client/guides/android-device.md) · [Physical iPhone](apps/client/guides/ios-device.md) · [Emulators and simulators](apps/client/README.md#run-an-emulator-or-simulator)

With Docker running, start the seeded local database with `task supabase:start`. The initial migration creates the catalog and the ranked search RPC on the first start. [Local Supabase setup](supabase/README.md)

## Import the full catalog locally

With Docker running, execute these commands from the repository root. The full import runs in kind and uses every eligible artist. The local cache survives restarts.

```sh
task worker:setup
task worker:refresh:full
```

The refresh command prints a log command you can run in a second terminal to watch each archive download. For disk requirements, offline replays and recovery, see [Run a full MusicBrainz import locally](services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally). For deployment, see the [GKE refresh runbook](docs/runbooks/catalog-refresh.md).

| Directory | What belongs there |
|---|---|
| `apps/client/` | Flutter UI, Supabase adapter, platform runners, and client tests |
| `services/catalog-worker/` | Python MusicBrainz snapshot importer, worker image, and recovery commands. [Worker setup](services/catalog-worker/README.md) |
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
