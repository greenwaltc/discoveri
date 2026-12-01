# 0038. Select ranking when an explicit release-context backfill completes

**Accepted · 2026-11-30**

The explicit local backfill Job prepares and selects release context for the same active generation. It holds the import session lock across both operations and uses the maintenance selector's readiness and publication revision checks. The worker can select a completed backfill through a dedicated function. The maintenance role retains rollback. The task checks database selection after Job completion.

Preparation ranges commit independently. A retry after a finished build proceeds to selection, and repeating selection is safe while the pinned generation and publication revision remain current. Regular imports select their ranking data in the existing generation publication transaction. The normal startup and scheduled workflows have no one-off backfill step.

[Ranking decision](0035-search-ranking-signals.md) · [Backfill runbook](../../docs/runbooks/relational-catalog-refresh.md#backfill-release-context-for-the-active-local-catalog) · [Activation migration](../../supabase/migrations/20261130000600_activate_release_context_backfill.sql)
