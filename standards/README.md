# Discoveri development standards

Affected boundaries → standards below. Intended behavior → linked plans.

| If you are changing… | Read | Plan |
|---|---|---|
| A component boundary, shared rule or public interface | [Architecture and decomposition](engineering/architecture.md) | [Overview](../project_plan/README.md) |
| Code structure, dependency injection, inheritance, factories or application settings | [Code design and application configuration](engineering/design-and-configuration.md) | [Overview](../project_plan/README.md) |
| Design pattern selection | [Design patterns](engineering/design-patterns.md) | [Overview](../project_plan/README.md) |
| Code, comments, dependencies or review workflow | [Implementation and review](engineering/implementation.md) · [Code comments](engineering/implementation.md#code-comments) | [Build order](../project_plan/README.md) |
| Dart, Flutter, UI states, accessibility or entity links | [Client](components/client.md) | [Flutter client](../project_plan/flutter-client.md) |
| SQL schema, permissions, migrations or generation lifecycle | [Catalog](components/catalog.md) | [Catalog database](../project_plan/catalog.md) |
| Normalization, retrieval, ranking or the search interface | [Search](components/search.md) | [Search](../project_plan/search.md) |
| Taskfile, shell, Docker, Colima or Supabase CLI | [Local development and images](platform/local-and-images.md) | [Local development](../project_plan/local-development.md) |
| Pulumi, Google Cloud, identity, cost or managed Supabase | [Cloud infrastructure](platform/cloud.md) | [Cloud infrastructure](../project_plan/cloud-infrastructure.md) |
| YAML, Kubernetes workloads, Kustomize or Argo CD | [Deployment manifests](platform/manifests.md) | [Build and delivery](../project_plan/delivery.md) |
| GitHub Actions, GHCR, promotion or mobile distribution | [Build and release](platform/release.md) | [Build and delivery](../project_plan/delivery.md) |
| Fixtures, test coverage, relevance or latency | [Testing and benchmarks](quality/testing.md) | [Acceptance and benchmarks](../project_plan/acceptance.md) |
| Application log events, severity, fields or redaction | [Structured logging](quality/logging.md) | [Elasticsearch roadmap](../project_plan/elasticsearch-roadmap.md) |
| Runtime signals, incident diagnosis or recovery | [Operations](quality/operations.md) | [Acceptance](../project_plan/acceptance.md) and [delivery](../project_plan/delivery.md) |

Update affected plans, contracts, tests and standards when agreed behavior changes. Document local exceptions in the pull request with scope, constraint, evidence and revisit criteria. Keep versions, resource sizes, ranking weights and batch sizes with code and measurements.
