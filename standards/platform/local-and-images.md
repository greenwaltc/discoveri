# Local development and images

Use the project-pinned CLI and Flutter toolchains. Supply the local Supabase URL and publishable key through the Flutter launchers for live search. Run automated checks with test data. Start local Supabase separately for catalog work and retain its volumes when shutting down. [Local workflows](../../project_plan/local-development.md)

## Maintain composed workflows

Trace callers when changing a Taskfile recipe, prerequisite, shared script, or the lifetime of a resource. Keep the owning docs and recipes together. Check a fresh setup when startup changes, existing state when an upgrade changes, and shutdown or cleanup when resource lifetimes change. Use the same commands and lockfiles locally and in CI.

For future deployment images, separate build and runtime dependencies, pin trusted base images, and inject secrets through the owning platform. Verify the image through its normal entry point.
