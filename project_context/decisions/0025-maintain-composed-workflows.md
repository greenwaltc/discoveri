# 0025. Maintain composed Taskfile workflows

**Accepted · November 28, 2026**

Review the composed Taskfile workflows affected by each component change. Update the relevant recipe or shared child task and its documentation in the same change. Verify the behavior through the affected entry point so a change to a shared step is checked in the workflow that uses it.

Cold start owns first-run preparation. Warm start owns routine startup with retained state. Catalog imports and verification have their own entry points. Changes to resources also trigger the teardown review defined in ADR 0024. [Local development lifecycle](0023-development-lifecycle-tasks.md) · [Cleanup maintenance](0024-maintain-local-cleanup.md) · [Composed workflow standard](../../standards/platform/local-and-images.md#maintain-composed-workflows)
