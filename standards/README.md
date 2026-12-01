# Discoveri development standards

Use the table to find the standard for the boundary you are changing. Consult the linked plan when you need to establish intended behavior. Code locations and checks refer to the planned monorepo.

| If you are changing… | Read | Plan |
|---|---|---|
| A component boundary, shared rule or public interface | [Architecture and decomposition](engineering/architecture.md) | [Overview](../project_plan/README.md) |
| Code structure, dependency injection, inheritance, factories or application settings | [Code design and application configuration](engineering/design-and-configuration.md) | [Overview](../project_plan/README.md) |
| Design pattern selection | [Design patterns](engineering/design-patterns.md) | [Overview](../project_plan/README.md) |
| Code, comments, dependencies or review workflow | [Implementation and review](engineering/implementation.md) · [Code comments](engineering/implementation.md#code-comments) | [Build order](../project_plan/README.md) |
| Dart, Flutter, UI states, accessibility or entity links | [Client](components/client.md) | [Flutter client](../project_plan/flutter-client.md) |
| SQL schema, permissions, migrations or generation lifecycle | [Catalog](components/catalog.md) | [Catalog database](../project_plan/catalog.md) |
| RPC, JSON, normalization, ranking or indexes | [Search](components/search.md) | [Search and RPC](../project_plan/search.md) |
| Python CLI, MusicBrainz dumps or ETL | [Snapshot worker](components/worker.md) | [Snapshot importer](../services/catalog-relational-worker/README.md) |
| Taskfile, shell, Docker, Colima, kind or Supabase CLI | [Local development and images](platform/local-and-images.md) | [Local development](../project_plan/local-development.md) |
| Pulumi, Google Cloud, identity, cost or managed Supabase | [Cloud infrastructure](platform/cloud.md) | [Cloud infrastructure](../project_plan/cloud-infrastructure.md) |
| YAML, Kubernetes workloads, Kustomize or Argo CD | [Deployment manifests](platform/manifests.md) | [Build and delivery](../project_plan/delivery.md) |
| GitHub Actions, GHCR, promotion or mobile distribution | [Build and release](platform/release.md) | [Build and delivery](../project_plan/delivery.md) |
| Fixtures, test coverage, relevance or latency | [Testing and benchmarks](quality/testing.md) | [Acceptance and benchmarks](../project_plan/acceptance.md) |
| Runtime signals, incident diagnosis or recovery | [Operations](quality/operations.md) | [Acceptance](../project_plan/acceptance.md) and [delivery](../project_plan/delivery.md) |

Apply the shared engineering guidance and the guides for each boundary the change crosses. For example, an alias-ranking change needs the search guide and relevance cases. An added source field also needs a worker fixture if the field comes from the dump. Each guide gives review evidence and links to primary references where they inform a rule.

When a change revises agreed behavior, update the plans, contract examples, tests or standards that would otherwise describe the old behavior. For a local implementation exception, explain the constraint, scope, evidence and condition for revisiting it in the pull request. Versions, resource sizes, ranking weights and batch sizes belong with the implementation and its measurements.
