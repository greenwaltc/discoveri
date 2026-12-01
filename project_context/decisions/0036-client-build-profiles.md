# 0036. Use Flutter build profiles with environment overrides

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-30**

Use the same Taskfile release entry point locally and in CI. Keep dev, staging, and production defaults in client-owned JSON profiles. Resolve each public Supabase setting from its environment variable when present, then validate the pair before building.

Put web settings in the bundle's runtime `config.json`. An empty pair leaves the bundle ready for deployment-time configuration and immutable image promotion. Require the pair for native builds and embed it as Dart defines. Debug launchers can discover local Supabase for hot reload.

[Component configuration](0014-component-configuration.md) · [GitOps promotion](0006-delivery.md) · [Client build guide](../../apps/client/README.md#build-by-environment)
