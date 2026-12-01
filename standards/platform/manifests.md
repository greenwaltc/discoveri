# Kubernetes, Kustomize and Argo CD

Keep reusable manifests under `deploy/kubernetes/base/` and Argo CD applications under `deploy/argocd/`. Use small overlays for environment differences. Render them with the pinned Kustomize version and inspect effective resource settings. [Kustomize documentation](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/kustomization/)

Give each workload a scoped service account. Disable automatic API-token mounting where unused. Restrict privilege escalation, choose measured resource requests, and inject secrets through environment-specific references. Keep readiness tied to whether a workload can serve its intended traffic.

When a migration gates a workload, verify ordering through a reconciled Argo CD sync and test that a failed migration prevents rollout. [Argo CD sync phases and waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/) · [Delivery plan](../../project_plan/delivery.md)
