# 0005. Provision shared GKE infrastructure with Pulumi and Python

**Accepted · 2026-11-18**

Use Python Pulumi for one GKE Autopilot cluster in `us-central1`. Staging and production have separate namespaces, identities and managed Supabase projects. Pulumi owns cloud resources and stores state durably outside Git. Manifests own workload configuration.

Sharing cuts duplication and couples failure and capacity. Minimize GCP and Supabase cost with no fixed ceiling. Size from latency, import time and peak storage. Select the database region by availability and measured latency.

[Cloud plan](../../project_plan/cloud-infrastructure.md) · [Cloud standards](../../standards/platform/cloud.md)
