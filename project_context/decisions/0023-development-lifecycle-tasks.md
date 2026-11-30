# 0023. Compose local development lifecycle tasks

**Accepted · 2026-11-28**

Keep ordered composed tasks atop the root Taskfile. Cold start installs pinned tools and client dependencies, then calls warm start. Warm start reuses or starts Supabase, migrates and launches Flutter. Imports create their own local cluster and use explicit commands.

Shutdown removes the worker cluster before stopping Supabase. Cleanup also clears generated Flutter output. Preserve volumes, cache and shared Docker. Reset requires an explicit task. Flutter owns its debug connection and phone transport for the foreground session.

[Taskfile](../../Taskfile.yml) · [Local workflows](../../project_plan/local-development.md#local-development-workflows) · [Snapshot caching](0019-snapshot-cache-and-jobs.md)
