# Local development, scripts and container images

Use Colima's Docker runtime on macOS and Docker on Linux CI. Run Kubernetes in kind and the Supabase CLI stack alongside it. Keep kind networking and registry settings in `infrastructure/local/`, database settings in `supabase/config.toml` and orchestration in `scripts/`. Document compatible pinned versions and a short preflight that identifies the selected Docker and Kubernetes contexts. [Colima](https://github.com/abiosoft/colima) · [kind local registry](https://kind.sigs.k8s.io/docs/user/local-registry/)

Pin project CLIs in `mise.toml` and commit `mise.lock`. When a tool changes, update the pin and run `mise lock` to regenerate the entries for both supported platforms. Review changed URLs and checksums, then exercise `mise install --locked` and the tool's version command. Use the same lockfile in CI. Keep Flutter's SDK pin in the client and use the host's browser, native SDKs, and container engine. [mise lockfile guidance](https://mise.jdx.dev/dev-tools/mise-lock.html)

In Taskfile recipes, run mise-managed CLIs and the scripts that invoke them through `mise exec --`. This gives each recipe and its subprocesses the pinned toolchain without shell activation.

Use the shared SDK launcher for tasks that run Flutter or Dart. Validate the Flutter version before booting a device for an app launch. Resolve Dart from the chosen Flutter SDK. [Flutter SDK selection](../../project_context/decisions/0012-flutter-sdk-selection.md)

| Local workflow | Behavior a contributor can rely on |
|---|---|
| `dev:cold-start` and `dev:warm-start` | Prepare dependencies on cold start. Start or reuse project-owned Supabase, apply migrations and launch Flutter. Seed on the first database initialization. |
| `dev:shutdown` and `dev:cleanup` | Scope teardown to the local project and preserve data volumes and snapshot downloads. Cleanup also removes generated Flutter files. Put database reset behind a separate, explicitly named command. |
| `relational:refresh:*` | Use `dev:backend` to start and migrate the same local Supabase project that Flutter uses. Publish through the generation lifecycle. |
| `dev:check` and `relational:integration -- --kind` | Run offline checks and a disposable fixture import with public search, respectively. Propagate failing steps to the exit status. |

Keep tasks short enough to show what they invoke. Describe public tasks and use dependencies for genuine prerequisites. Put multi-step control flow in a script with a declared interpreter, named inputs and useful error messages. Quote shell expansions, pass arguments as distinct words and propagate failures, including pipeline failures in shells that support them. Use run-specific temporary paths and cleanup traps that preserve the original exit status. Exercise scripts under their declared shell on macOS and Linux. [Shell style guide](https://google.github.io/styleguide/shellguide.html)

Use project-scoped cluster names, containers, ports and volumes. Check the context before changing resources. Probe readiness with bounded waits and report the failing service. Configure a reachable endpoint for each caller, including kind pods, host browsers, simulators, emulators and physical devices. Test the endpoint from the caller's network context. Keep local/CI schedules suspended, credentials disposable and persistent volumes and downloaded dumps outside Git.

## Maintain composed workflows

Review composed Taskfile workflows when any component changes its prerequisites, configuration, interfaces, resources, or verification steps. Trace shared child tasks to each affected caller. Update the owning child task when the change applies to all callers, and update the composition when the workflow needs a step added, removed, or reordered. Keep the relevant setup, usage, and recovery guides current in the same change.

| Workflow | When to review it |
|---|---|
| `dev:cold-start` | First-run setup changes, such as pinned tools, dependency installation, or initialization. |
| `dev:warm-start` and `dev:backend` | Required services, migrations, readiness, launch options, or reuse of existing state changes. Put shared backend steps in `dev:backend` so both startup paths inherit them. |
| `relational:refresh:*` | Worker setup, import modes, arguments, or recovery behavior changes. Keep catalog imports explicit and scoped to their destination. |
| `dev:check` and other verification workflows | A component's checks, test prerequisites, or failure reporting changes. |

Apply the same review to component-level and future compositions. Verify changed behavior through the affected composed entry points. Use a fresh setup for first-run changes, existing state for warm-start changes, and bounded fixtures for import changes where they exercise the affected path. Use a disposable environment for tests that could disrupt active local services or modify existing data. [Local development workflows](../../project_plan/local-development.md#local-development-workflows)

### Maintain local cleanup

Review `dev:cleanup` and the child tasks it calls, including `dev:shutdown`, whenever a change affects local resources. Check additions, removals, replacements, and changes to names, paths, ownership, dependencies, or lifetimes. This includes optional development workflows, running services and jobs, mounts and volumes, and generated files or scratch data.

Update teardown in the same change. Reuse existing component cleanup when it already covers the resource, remove obsolete steps, and stop dependents before their dependencies. Account for resources that are absent or left behind by a partial start. Preserve durable project data, reusable snapshot downloads, and shared resources. Keep destructive resets in explicit tasks.

When behavior changes, update the affected setup or recovery guide and verify the composed `dev:cleanup` command in a disposable environment. Check that it removes the intended resources, preserves retained state, and can be rerun. [Local development workflows](../../project_plan/local-development.md#local-development-workflows)

## Dockerfiles

Build two application images, a static Flutter web server and the Python CLI. Separate build and runtime stages where that removes build-time tooling. Pin trusted base images by digest and review updates. Copy lockfiles before source for dependency caching, use a small build context and exclude credentials, snapshots, volumes and build output with `.dockerignore`. Run as a non-root user, use exec-form entry points and give the worker an explicitly writable scratch location. [Docker build practices](https://docs.docker.com/build/building/best-practices/)

Serve the public Supabase configuration at web runtime. Match cache headers to asset lifetimes so a promoted image picks up the correct environment configuration. Deliver secrets through runtime references to the process that needs them. Verify a clean checkout can import and search fixtures without a cloud account and that both runtime images work on the architecture used by the target cluster. [Local development plan](../../project_plan/local-development.md)
