# 0010. Compose local development lifecycle tasks

**Accepted · 2026-11-28**

Root Taskfile. Ordered composed tasks at top. Cold start installs pinned tools and client dependencies, then calls warm start. Warm start launches Flutter with bundled search results.

Cleanup clears generated Flutter output. Start and stop local Supabase separately for catalog work and retain its volumes when stopping.

[Taskfile](../../Taskfile.yml) · [Local workflows](../../project_plan/local-development.md#local-development-workflows)
