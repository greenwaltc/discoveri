# 0016. Use a shared logging contract in both development modes

**Accepted · 2026-12-01**

Prototype for minimal, traceable changes. Production for deployment hardening. Both modes use production-compatible infrastructure that runs locally and share an application event schema. This lets a developer inspect a failure locally and later find the same event in a telemetry backend.

Choose the collection and export tools when hosted telemetry is needed. Keeping destination-specific mappings at the collector allows that choice to change independently of the application.

[Agent settings](../../AGENTS.md#agent-settings) · [Structured logging](../../standards/quality/logging.md)
