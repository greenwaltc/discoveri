# 0011. Maintain local cleanup as the stack evolves

**Accepted · 2026-11-28**

Change local resource creation, retention or shutdown? Update teardown recipes and docs together. Reuse cleanup already reached by the composition. Verify through the composed task on disposable resources and preserve both the data and shared services defined by the lifecycle decision.

[Local development lifecycle](0010-development-lifecycle-tasks.md) · [Composed workflow standard](../../standards/platform/local-and-images.md#maintain-composed-workflows) · [Taskfile workflow decision](0012-maintain-composed-workflows.md)
