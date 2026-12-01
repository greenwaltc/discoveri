# 0024. Maintain local cleanup as the stack evolves

**Accepted · 2026-11-28**

Whenever local resource creation, retention or shutdown changes, update affected teardown recipes and docs in the same change. Reuse cleanup already reached by the composition. Verify through the composed task on disposable resources and preserve both the data and shared services defined by the lifecycle decision.

[Local development lifecycle](0023-development-lifecycle-tasks.md) · [Local cleanup standard](../../standards/platform/local-and-images.md#maintain-local-cleanup) · [ADR 0025](0025-maintain-composed-workflows.md)
