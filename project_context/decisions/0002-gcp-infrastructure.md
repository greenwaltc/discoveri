# 0002. Provision shared GKE infrastructure with Pulumi and Python

**Accepted · 2026-11-18**

One shared GKE Autopilot cluster via Python Pulumi in `us-central1`. Give staging and production separate namespaces and identities. Pulumi owns cloud resources and stores state durably outside Git. Manifests own workload configuration.

Sharing cuts duplication and couples failure and capacity. Minimize infrastructure cost with no fixed ceiling. Size from measured latency, compute, and storage.

[Cloud plan](../../project_plan/cloud-infrastructure.md) · [Cloud standards](../../standards/platform/cloud.md)
