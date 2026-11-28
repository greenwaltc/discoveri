# 0023. Compose local development lifecycle tasks

**Accepted · November 28, 2026**

Start and teardown workflows call ordered component tasks from the top of the root Taskfile. Cold start resolves locked tool and client dependencies, then delegates to warm start. Warm start starts or reuses Supabase, applies pending migrations, and runs Flutter on the requested target. The worker cluster and MusicBrainz refresh have separate entry points because normal app development can use the seed or an existing catalog.

Shutdown removes the disposable local worker cluster before stopping Supabase. Cleanup also removes generated Flutter output. Both preserve the local database, host snapshot cache and shared Docker engine. Database reset still requires an explicit database task. The next composed import recreates the cluster. Flutter owns its debug connection and any phone-specific transport for the lifetime of its foreground session.

[Taskfile](../../Taskfile.yml) · [Local workflows](../../project_plan/local-development.md#local-development-workflows) · [Snapshot caching](0019-snapshot-cache-and-jobs.md)
