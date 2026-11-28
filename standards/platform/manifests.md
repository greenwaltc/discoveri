# Kubernetes, Kustomize and Argo CD

## Resource ownership

Keep reusable manifests in `deploy/kubernetes/base/`. Maintain one definition for the web Deployment and Service, import Job template, weekly CronJob, independent expired-generation cleanup and release-scoped migration Job. Keep Argo CD Applications and bootstrap under `deploy/argocd/`. Local, CI, staging and production overlays patch their actual differences, including namespace, endpoint, digest, resource requests, schedule and secret references. [Kustomize documentation](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/)

Use two-space YAML indentation, stable names and labels, explicit resource kinds and API versions, and quoted strings where implicit typing could change a value. Keep Service selectors consistent with pod labels. Use narrow patches tied to resource identity. Render every overlay with the pinned Kustomize version and inspect effective objects, including the nested CronJob pod spec. Fail validation on duplicate keys, unknown fields or absent required configuration.

## Workload behavior

- Give each workload a scoped service account. Disable automatic API-token mounting where it is unused. Restrict privilege escalation, run as non-root and mount writable storage only where needed. Inject secrets by environment-specific references. Treat rendered manifests and base64-encoded Secret data as readable by anyone with access to them.
- Set measured CPU, memory and temporary disk requests. Set limits with enough headroom for measured peaks and verify effective settings on Autopilot. Give the web Deployment a readiness check for serving its local assets and public configuration. Keep liveness independent of a temporary Supabase outage.
- Use the same worker entry point for the bootstrap Job and scheduled imports. Set `full` mode explicitly for both production workloads. Set `spec.schedule` to `"0 3 * * 0"`, `spec.timeZone` to `America/Denver` and `concurrencyPolicy` to `Forbid`. Local and CI suspend both schedules. CI exercises subset fixtures. Local manual Jobs can explicitly select full mode with host-backed verified input. Use a pod-owned generic ephemeral volume with a Delete storage class and a finished-Job TTL on GKE. Set bounded retries, runtime and history retention from observed runs. CronJob concurrency applies only to its own Jobs, so manual starts and retries also require database coordination. [Kubernetes CronJob semantics](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/)

## Deployment ordering

Make the migration a prerequisite for dependent workloads using a full Argo CD sync with a PreSync hook or ordered sync waves and Job health. Ensure prerequisites such as secret references, identity and connectivity exist before the Job starts. Bind migration input to the release revision and serialize actual database migration work. Use recorded migration history so a resync or interrupted Job can complete safely. Configure hook identity and cleanup so stale Jobs cannot satisfy a later release or suppress a necessary retry. Selective sync skips hooks and cannot serve as a release path that depends on them. [Argo CD sync phases and waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/)

Verify that a failing migration prevents dependent workload rollout, a healthy migration permits it and a repeat sync preserves database state. `kind` verifies rendered manifests and fixture Jobs. Demonstrate controller ordering in an environment actually reconciled by Argo CD. Verify managed permissions and HTTPS in staging. [Build and delivery plan](../../project_plan/delivery.md)
