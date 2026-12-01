# MusicBrainz snapshot worker

The Python worker in `services/catalog-relational-worker/` verifies one dated core snapshot, loads selected tables into job-owned scratch PostgreSQL, and publishes a validated candidate to Supabase. Keep argument validation and exit codes at the CLI boundary. Log the stage, logical input, counts, elapsed time, and actionable error context. [Worker guide](../../services/catalog-relational-worker/README.md) · [Python conventions](../engineering/implementation.md)

| Stage | Responsibility |
|---|---|
| Resolve | Pin the dated snapshot, verify the signed manifest and bind its digest, mode, allowlist revision and pipeline to the run. |
| Acquire | Support byte-range resume with length, checksum and decoder completion checks. Keep a verified current archive locally across Jobs and use job-owned scratch in cloud. |
| Stage | Load allowlisted core tables with typed COPY. Validate the schema sequence and required archive members. Avoid retaining expanded copies. |
| Project | Include all eligible artists, recordings and Album/EP release groups in full mode. In subset mode select by allowlist, then include the artists needed for credits. Preserve MBIDs, credit order, aliases and the artwork edition ordering. Store one generation-scoped group mapping per chosen artwork edition. |
| Load and prepare | Relay bounded typed COPY ranges through scoped database operations. Keep checkpoints atomic with their writes. Seal counts before building search data in resumable ranges. |
| Publish | Validate relationships, counts and indexes before switching the active pointer. Keep receipt, replay and rollback semantics covered by tests. |

Prepare official release membership separately from artwork selection. Use the same scope and source projection for a weekly candidate and its equivalent one-off build. Compare the source and destination identities of each range before its data, digest and cursor commit. [Release-context guide](../../project_plan/ranking/03-release-context.md)

Run `task relational:check` and `task relational:integration`. Exercise a malformed archive, interrupted COPY and preparation, repeat publication, rollback and expiry. Check ordered search output through the anonymous RPC. Record full-file scan and scratch use even for subset imports. [Source contract](../../services/catalog-relational-worker/SOURCE.md) · [Operations standard](../quality/operations.md)
