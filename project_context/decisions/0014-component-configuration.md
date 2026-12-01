# 0014. Resolve application settings at component entry points

**Accepted · 2026-11-23**

Each independently released component validates external settings at entry and passes typed settings and dependencies inward. Flutter accepts public values and hosted web injects them at runtime for image reuse. Job environment supplies worker credentials. This catches configuration errors at startup and supports isolated tests. Change the owning README and boundary checks with external settings.

[Code design and configuration](../../standards/engineering/design-and-configuration.md) · [Flutter plan](../../project_plan/flutter-client.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`)
