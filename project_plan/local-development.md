# Local development

Colima provides the Docker runtime on macOS. **kind** runs Kubernetes nodes as containers so a developer and a Linux CI runner can exercise the same manifests. The Supabase CLI runs a separate local stack alongside the cluster, matching the production boundary between GKE and managed Supabase.

## Install the project CLIs

Install mise `2026.11.10` or newer with your host package manager. On macOS with Homebrew, run `brew install mise`. See the [mise installation guide](https://mise.jdx.dev/installing-mise.html) for Linux. Review the repository's [tool configuration](../mise.toml) before trusting it. From the repository root, run the following commands.

```sh
mise trust mise.toml
mise install --locked
mise exec -- task tools:check
```

This installs Task, Supabase CLI, Pulumi, kubectl, Kustomize, kind, Argo CD CLI, Python, and uv in mise's user tool store. Apple Silicon macOS and x86-64 Linux have locked artifacts.

If `task` is already on your `PATH`, run `task <name>` directly. If Task is installed only through mise, run `mise exec -- task <name>`. Tasks launch pinned tools through mise, so both forms work without shell activation. Use `task tools:install` to reinstall missing locked tools and `sh scripts/dev/check-tools.sh` to check for missing pins before Task is available. To run a tool directly, use `mise exec -- <command>`.

## Install host tools for the work you do

- **Flutter.** Install the SDK version pinned in the client. Task resolves it with the shared Flutter launcher and uses its bundled Dart. Keep Flutter, Chrome, Xcode, and Android Studio or the Android SDK on the host. Run `task client:doctor` to inspect your setup. The client tasks discover and run on connected phones, emulators and simulators. For local phone runs, the launcher manages ADB port forwarding on Android and an HTTPS proxy on iPhone (install Caddy on the Mac). Physical phones can also use an explicit HTTPS Supabase endpoint. [Android setup](../apps/client/guides/android-device.md) · [iPhone setup](../apps/client/guides/ios-device.md)
- **Local services.** On macOS, install Colima and the Docker CLI with `brew install colima docker`, then start Colima with `colima start`. On Linux, use a configured Docker Engine. Check `docker context show` and `docker info` before running Supabase or kind.
- **Cloud access.** Install Google Cloud CLI and the GKE auth plugin when you need cluster access. Check the target cluster's Kubernetes version against the pinned kubectl minor before use. [GKE cluster access](https://cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl) · [Kubernetes version skew](https://kubernetes.io/releases/version-skew-policy/)

## Local catalog imports

Run `task worker:setup` and then `task worker:refresh:full` to import the complete search catalog into local Supabase. Use `task worker:refresh` for the development artist subset. Both use the same suspended CronJob template. Only a manual Job runs locally. [Full import, cache sizing and offline commands](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

Use `task worker:stop` to stop a running local refresh. Rerun the same mode with the same snapshot date to continue from the host cache. [Stopping and resuming](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

## Planned local workflows

Use `task supabase:clear` to erase local data and replay migrations for an empty catalog. Use `task supabase:reset` to erase local data and reload the seed. [Local Supabase setup](../supabase/README.md)

| Planned command | What it should do |
|---|---|
| `task dev` | Start local Supabase, apply migrations and seed a fixture. Launch Flutter with hot reload. Allow a developer to run the worker manually on local files. |
| `task verify` | Create a disposable kind environment, build the production images, make them available to the cluster, deploy the CI overlay, run migrations and a fixture import, then exercise the public search path. |
| `task down` | Stop project-owned local resources. Provide separate explicit reset behavior for disposable volumes. |

Put runtime and kind registry configuration in `infrastructure/local/`, orchestration in `scripts/`, and database configuration in `supabase/config.toml`. Pin compatible tools and commit application lockfiles. Make the supplied database and HTTPS endpoints reachable from the relevant pod, host browser, emulator or device. Loopback refers to the process's own network environment.

Local and CI overlays suspend the schedule and supply disposable credentials. Run fixture imports in `subset` mode with a checked-in artist allowlist. Keep small deterministic fixtures in Git and put downloaded snapshots and database volumes outside it. On a clean checkout, the fixture import and search should work using the documented prerequisites, without cloud accounts. Use staging to validate GCP IAM, managed Supabase latency and production-scale imports.
