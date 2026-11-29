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

If `task` is already on your `PATH`, run `task <name>` directly. If Task is installed only through mise, run `mise exec -- task <name>`. Tasks launch pinned tools through mise, so both forms work without shell activation. Use `sh scripts/dev/check-tools.sh` to check for missing pins before Task is available. To run a tool directly, use `mise exec -- <command>`.

## Install host tools for the work you do

- **Flutter.** Install the SDK version pinned in the client. Task resolves it with the shared Flutter launcher and uses its bundled Dart. Keep Flutter, Chrome, Xcode, and Android Studio or the Android SDK on the host. Run `task client:doctor` to inspect your setup. The client tasks discover and run on connected phones, emulators and simulators. For local phone runs, the launcher manages ADB port forwarding on Android and an HTTPS proxy on iPhone (install Caddy on the Mac). Physical phones can also use an explicit HTTPS Supabase endpoint. [Android setup](../apps/client/guides/android-device.md) · [iPhone setup](../apps/client/guides/ios-device.md)
- **Local services.** On macOS, install Colima and the Docker CLI with `brew install colima docker`. Run `colima start` once to create the default Docker environment and select its context. Later starts can restart it automatically when the `colima` context is selected. For another local Docker context, start its engine yourself. Use a local Unix socket on macOS or Linux.
- **Cloud access.** Install Google Cloud CLI and the GKE auth plugin when you need cluster access. Check the target cluster's Kubernetes version against the pinned kubectl minor before use. [GKE cluster access](https://cloud.google.com/kubernetes-engine/docs/how-to/cluster-access-for-kubectl) · [Kubernetes version skew](https://kubernetes.io/releases/version-skew-policy/)

## Local development workflows

Run from the repository root. `task --list --sort=none` lists the composed tasks in file order.

| Command | What it does |
|---|---|
| `task dev:cold-start` | Install or reuse locked CLIs, resolve Flutter dependencies and run warm start. Useful on a fresh checkout or after lockfile changes. |
| `task dev:warm-start` | Start or reuse local Supabase, apply pending migrations and launch Flutter with hot reload. The first Supabase start loads the seed. |
| `task dev:shutdown` | Delete local import clusters and their Jobs, then stop both Supabase projects with their volumes preserved. |
| `task dev:cleanup` | Run shutdown, then clear Flutter build output and generated package metadata. |
| `task dev:backend` | Start and migrate Supabase for work without a Flutter session. |
| `task dev:import` or `task dev:import:full` | Prepare the worker and run a single import with the development artist allowlist or the full catalog. |
| `task relational:refresh:full` or `task relational:refresh:subset` | Prepare the isolated Supabase and kind resources and import the MusicBrainz core dump. [Relational importer](../services/catalog-relational-worker/README.md) |
| `task dev:check` | Check the search contract, analyze and test Flutter, and run offline worker checks. Use `task worker:integration:kind` for a disposable fixture import and public search. |

Starts use Chrome by default. For mobile, supply both values, for example `task dev:warm-start PLATFORM=android DEVICE=Pixel_7`. Press `q` in the Flutter terminal before shutdown or cleanup so Flutter releases its device connection and proxy. Run teardown on the same reachable Docker context used for startup. Both teardown tasks preserve database volumes, the snapshot cache and the shared Docker engine. Use `client:mobile:shutdown` to stop a selected emulator or simulator.

When a component changes, check the workflows that set it up, run it, verify it, or tear it down. Update the affected tasks and guides in the same change. Put first-run setup in cold start and shared service startup in the relevant child task so both cold and warm starts use it. [Composed workflow standard](../standards/platform/local-and-images.md#maintain-composed-workflows)

Use `task supabase:clear` to erase local data and replay migrations for an empty catalog. Use `task supabase:reset` to erase local data and reload the seed. [Local Supabase setup](../supabase/README.md)

Pass `-- --snapshot YYYYMMDD-HHMMSS` or `-- --offline YYYYMMDD-HHMMSS` to either import workflow. Use `task worker:stop` to cancel one refresh and rerun the same mode and date to resume from the host cache. [Import and recovery](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

Put runtime and kind registry configuration in `infrastructure/local/`, orchestration in `scripts/`, and database configuration in `supabase/config.toml`. Pin compatible tools and commit application lockfiles. Make the supplied database and HTTPS endpoints reachable from the relevant pod, host browser, emulator or device. Loopback refers to the process's own network environment.

Local and CI overlays suspend the schedule and supply disposable credentials. Run fixture imports in `subset` mode with a checked-in artist allowlist. Keep small deterministic fixtures in Git and put downloaded snapshots and database volumes outside it. On a clean checkout, the fixture import and search should work using the documented prerequisites, without cloud accounts. Use staging to validate GCP IAM, managed Supabase latency and production-scale imports.

For a physical iPhone session against the isolated relational destination, pass `LOCAL_CATALOG=relational` to `dev:warm-start` along with the platform and device. Cold start forwards the same selection. Shutdown and cleanup use the relational destination's existing data-preserving teardown. [iPhone guide](../apps/client/guides/ios-device.md)
