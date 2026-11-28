# MusicBrainz snapshot importer

The Python worker in `services/catalog-worker/` turns MusicBrainz metadata into rows for the [catalog publication contract](catalog.md). Build one CLI and one Docker image. Invoke it as a one-off Job for bootstrap and as a CronJob every **Sunday at 03:00 America/Denver**. Both use the same import path.

```mermaid
flowchart LR
    A["Pin dated manifest and verify signature"] --> B{"Already published in this database?"}
    B -->|yes| Skip["Return original generation"]
    B -->|no| Read["Read verified local files or download missing archives"]
    Read --> C["Deduplicate and load private candidate"]
    C --> D["Prepare search documents and validate"]
    D -->|pass| E["Publish and release scratch"]
    D -->|fail| F["Record failure and keep current catalog"]
```

**Inputs.** Resolve the selected source and database settings at the CLI entry point. Select the latest complete dated set of entity dumps by default. Record URLs, checksums and snapshot identifier before loading. Read artist, recording, release and release-group JSON. The recording archive contains standalone recordings. Read released recordings from the release archive and deduplicate by recording MBID. [Worker commands](../services/catalog-worker/README.md) [MusicBrainz datasets](https://metabrainz.org/datasets/postgres-dumps)

**Import scope.** Select the mode explicitly. In `subset` mode, require a nonempty YAML allowlist of artist MBIDs checked into Git. Use representative artists to cover aliases, non-Latin scripts, collaborations, and live recordings. Select recordings and Album/EP release groups credited to listed artists. Include collaborators as needed to resolve credits. Only the artists on the list select more recordings and release groups. In production, use `full` mode for bootstrap and refresh. All artist MBIDs in the snapshot are eligible automatically, and recordings and release groups follow the same entity and validation rules. [Import scope decision](../project_context/decisions/0009-catalog-import-scope.md)

**Transform.** Read compressed files incrementally on temporary disk. Preserve display text and stable MBIDs, deduplicate repeated entity references and emit typed rows in operator-sized batches for the candidate generation. Track input, included, rejected and emitted counts by entity type. Use the search component's preparation step so import and query normalization stay aligned.

**Retry and retention.** Record the mode and, in subset mode, the allowlist revision in the manifest. Skip an already published input with the same snapshot, mode, applicable allowlist revision, and pipeline version. Coordinate manual and scheduled jobs with a database lock and disable overlapping scheduled runs. A retry may download again and replace incomplete staging. Keep manifests, pipeline version, counts, validation reports and status. GKE reads one archive at a time on pod-owned disk. Job TTL and the storage reclaim policy release scratch after success or failure. Local Jobs reuse a signed, verified host cache across restarts, including explicit full-mode runs. [Cache and Job decision](../project_context/decisions/0019-snapshot-cache-and-jobs.md) An exact historical replay depends on continued access to the original snapshot.

**Develop in isolation.** Run both modes on tiny local fixtures. Exercise an added artist, a new recording by a listed artist, a collaborator's unrelated recording, missing or empty subset configuration, and a failed import followed by a retry. A second run of the same successful input must leave the active generation unchanged. Size disk and runtime from measured runs, including source scan costs in subset mode and peak candidate and index sizes in full mode.
