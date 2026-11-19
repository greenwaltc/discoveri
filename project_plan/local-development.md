# Local development

Colima provides the Docker runtime on macOS. **kind** runs Kubernetes nodes as containers so a developer and a Linux CI runner can exercise the same manifests. The Supabase CLI runs a separate local stack alongside the cluster, matching the production boundary between GKE and managed Supabase.

| Planned command | What it should do |
|---|---|
| `task dev` | Start local Supabase, apply migrations and seed a fixture. Launch Flutter with hot reload. Allow a developer to run the worker manually on local files. |
| `task verify` | Create a disposable kind environment, build the production images, make them available to the cluster, deploy the CI overlay, run migrations and a fixture import, then exercise the public search path. |
| `task down` | Stop project-owned local resources. Provide separate explicit reset behavior for disposable volumes. |

Put runtime and kind registry configuration in `infrastructure/local/`, orchestration in `scripts/`, and database configuration in `supabase/config.toml`. Pin compatible tools and commit application lockfiles. Make the supplied database and HTTPS endpoints reachable from the relevant pod, host browser, emulator or device. Loopback refers to the process's own network environment.

Local and CI overlays suspend the schedule and supply disposable credentials. Keep small deterministic fixtures in Git and put downloaded snapshots and database volumes outside it. On a clean checkout, the fixture import and search should work using the documented prerequisites, without cloud accounts. Use staging to validate GCP IAM, managed Supabase latency and production-scale imports.
