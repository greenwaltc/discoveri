# 0014. Resolve application settings at component entry points

**Status** · Accepted  
**Recorded** · 2026-11-23

Flutter and the import worker have separate release cycles and different access to credentials. Each component owns its configuration sources, validates external values at its entry point and supplies typed settings and external dependencies to its consumers. Flutter accepts only public settings. A hosted web deployment supplies them at runtime so the same image can be promoted. Worker credentials come from the job environment.

This keeps configuration errors close to startup and lets tests exercise business behavior with local collaborators. A change to an external setting also updates the owning component’s README and boundary checks. [Code design and configuration](../../standards/engineering/design-and-configuration.md) · [Flutter plan](../../project_plan/flutter-client.md) · [Worker plan](../../project_plan/relational-snapshot-import.md)
