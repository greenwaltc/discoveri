# Build and delivery

GitHub Actions runs checks and builds artifacts. GHCR (GitHub Container Registry) stores the web and worker images. Kustomize describes the differences between environments, and Argo CD watches Git and applies the desired configuration to Kubernetes.

```mermaid
flowchart TD
    PR["Pull request"] --> CI["Tests and fixture import in kind"]
    CI --> Merge["Merge passing change"]
    Merge --> Images["Publish immutable images to GHCR"]
    Images --> Staging["Update staging overlay"]
    Staging --> Sync["Argo CD deploys migrations and workloads"]
    Sync --> Check["Staging smoke test"]
    Check -->|approved promotion| Prod["Promote same digests to production"]
    Merge --> Mobile["Build signed Flutter apps"]
    Mobile --> Testers["TestFlight and Android internal testing"]
```

**Manifest ownership.** Keep a shared base under `deploy/kubernetes/base/` for the web Deployment and Service, import Job template and weekly CronJob, expired-generation cleanup, and release-scoped migration Job. Keep Argo application definitions and bootstrap configuration under `deploy/argocd/`. Overlays supply image references, environment endpoints, secrets, resource settings, and the explicit import mode. Production bootstrap and refresh use `full`. The production CronJob uses `0 3 * * 0` with `spec.timeZone: America/Denver`. CI uses a manual subset fixture Job. Local Jobs also support explicit full mode. [Catalog deployment and promotion](../docs/runbooks/relational-catalog-refresh.md)

**Release order.** A passing merge publishes images and advances staging automatically. Apply backward-compatible database migrations once per release before dependent workloads. A migration failure blocks rollout. Serve public Flutter web configuration at runtime so promotion can reuse the same image digest with the production Supabase project. Verify search through the deployed web page. Promote the tested digests to production after explicit approval. Routine app releases and weekly catalog updates have independent schedules.

**Recovery.** Revert a workload by restoring its previous digest in Git. Keep migrations compatible with the prior app and installed mobile clients, and defer destructive schema changes until safe. Catalog rollback uses the database generation pointer. Test these recovery paths separately.

**Client builds.** Use `task client:build:web` with both public settings empty for the portable web bundle. Supply the target environment's `config.json` at deployment. For mobile, select `APP_ENV` and `FLUTTER_TARGET` for `task client:build` and export the target project's public settings from the CI environment. Build iOS on a macOS runner and Android on a compatible runner. Keep signing credentials in CI secrets. TestFlight and Android internal testing receive the first builds. Record the build version and target Supabase environment for each artifact. [Environment profiles and build commands](../apps/client/README.md#build-by-environment)

**Independent check.** Render every overlay, deploy the fixture Job to kind, and prove that a failing migration stops deployment and a passing fixture import makes results available over HTTPS in staging.
