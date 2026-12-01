# Pulumi, GKE and managed Supabase

Use Python in `infrastructure/gcp/` to declare the shared GKE Autopilot cluster in `us-central1`, its networking and identity bindings. Keep resource declarations grouped by lifecycle and ownership. Separate shared resources from per-environment bindings. Give every resource a single state owner so creating a production environment cannot create a second cluster or take ownership of staging resources.

## State, configuration and handoff

- Use typed stack configuration with validated environment names, regions and identity inputs. Pass Pulumi outputs directly to dependent resources so the dependency graph reflects provisioning order. Keep logical names stable and review a rename for replacement or state migration.
- Keep state in a durable access-controlled backend outside Git. Treat secret inputs and derived outputs as secrets and limit state decrypt permissions. Export the cluster identity, region, environment mapping and workload identity references for delivery. Keep database passwords and signing material out of ordinary outputs, previews and logs. [Pulumi secret handling](https://www.pulumi.com/docs/iac/concepts/secrets/)
- Include a `pulumi preview` against the intended stack in infrastructure review. Explain additions, replacements, deletions, IAM changes and likely cost impact. In staging verify workload identity, scoped secret access, network reachability and connectivity to the correct Supabase project. Reconcile manual incident changes with declared state.

## Environment isolation

Staging and production share cluster capacity and a failure domain. Give each its own namespace, service accounts, database credentials, environment configuration and managed Supabase project. Scope Kubernetes RBAC and cloud IAM to the workload and environment. Grant GitHub Actions short-lived federated identity where cloud access is needed. For pods needing Google Cloud access, use Workload Identity Federation for GKE with a namespace- and service-account-specific principal. Test that the staging workload cannot read a production secret. [GKE Workload Identity Federation](https://cloud.google.com/kubernetes-engine/docs/concepts/workload-identity)

Pulumi owns cloud infrastructure. Kustomize and Argo CD own application resources. Agree which owner creates any prerequisite identity or namespace and pass its name across the boundary. Expose web traffic over HTTPS. Use verified TLS for managed database connections. Keep privileged Supabase connections limited to migration and worker identities according to their duties.

## Region, capacity and cost

Choose the nearest suitable available Supabase region using measured request latency. Record the region, database tier, data size and whether the import is running with every staging benchmark. Size Autopilot CPU, memory and ephemeral storage from measured peak and runtime. Include both retained generations, indexes, staging and temporary build space in database capacity estimates.

Compare recurring cluster, web, ingress, transfer and Supabase charges with per-import compute and storage. Minimize the combined cost that meets the acceptance targets. Keep raw input temporary by default. Add GCS caching only if measured retry savings justify storage, transfer, access policy and expiry. Re-evaluate sizing as the subset expands. [Cloud plan](../../project_plan/cloud-infrastructure.md)
