# 0024. Maintain local cleanup as the stack evolves

**Accepted · November 28, 2026**

Treat cleanup coverage as part of each component's local lifecycle. Changes that affect what local workflows create, retain, or shut down must update the relevant teardown task and documentation in the same change. Existing component cleanup can satisfy that requirement when the composed task already reaches it.

This extends the lifecycle decision by making teardown maintenance part of implementation and review. Verify changed cleanup through the composed task in a disposable environment while preserving the data and shared resources covered by the lifecycle decision. [Local development lifecycle](0023-development-lifecycle-tasks.md) · [Local cleanup standard](../../standards/platform/local-and-images.md#maintain-local-cleanup)

[ADR 0025](0025-maintain-composed-workflows.md) extends this review to startup, imports, checks, and other composed workflows.
