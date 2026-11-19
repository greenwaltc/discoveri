# 0005. Provision shared GKE infrastructure with Pulumi and Python

**Status** · Accepted  
**Recorded** · 2026-11-18

Use Pulumi with Python to provision one GKE Autopilot cluster in `us-central1`. Staging and production use separate namespaces, identities, and managed Supabase projects. Pulumi owns cloud resources. Application manifests own workload configuration. Keep Pulumi state in a durable backend outside Git.

One cluster reduces duplicated resources and gives both environments a shared failure domain and capacity pool. Minimize combined Google Cloud and Supabase cost, with no fixed ceiling. Size infrastructure from observed search latency, import runtime, and peak storage. Choose the Supabase region from availability and measured latency.

[Cloud plan](../../project_plan/cloud-infrastructure.md) · [Cloud standards](../../standards/platform/cloud.md)
