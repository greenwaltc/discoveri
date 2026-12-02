# 0011. Maintain local cleanup as the stack evolves

**Accepted · 2026-11-28**

Whenever local resource creation, retention or shutdown changes, update affected teardown recipes and docs in the same change. Reuse cleanup already reached by the composition. Verify through the composed task on disposable resources and preserve both the data and shared services defined by the lifecycle decision.

[Local development lifecycle](0010-development-lifecycle-tasks.md) · [Composed workflow standard](../../standards/platform/local-and-images.md#maintain-composed-workflows) · [Taskfile workflow decision](0012-maintain-composed-workflows.md)
