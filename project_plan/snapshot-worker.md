# MusicBrainz JSON snapshot importer

The Python worker in `services/catalog-worker/` turns MusicBrainz metadata into rows for the [catalog publication contract](catalog.md). Build one CLI and one Docker image. Invoke it as a one-off Job for bootstrap and as a CronJob every **Sunday at 03:00 America/Denver**. Both use the same import path. The core relational prototype has its own worker and local destination. [Relational importer](../services/catalog-relational-worker/README.md)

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

**Inputs.** Resolve the selected source and database settings at the CLI entry point. Select the latest complete dated set of entity dumps by default. Record URLs, checksums and snapshot identifier before loading. Read artist, recording, release and release-group JSON. The recording archive contains standalone recordings. Read released recordings from regular tracks, pregaps and data tracks and deduplicate by recording MBID. MusicBrainz can omit the regular track list for a medium with zero regular tracks. [Worker commands](../services/catalog-worker/README.md) · [MusicBrainz medium serializer](https://github.com/metabrainz/musicbrainz-server/blob/master/lib/MusicBrainz/Server/WebService/Serializer/JSON/2/Medium.pm)

**Import scope.** Select the mode explicitly. In `subset` mode, require a nonempty YAML allowlist of artist MBIDs checked into Git. Use representative artists to cover aliases, non-Latin scripts, collaborations, and live recordings. Select recordings and Album/EP release groups credited to listed artists. Include collaborators as needed to resolve credits. Only the artists on the list select more recordings and release groups. In production, use `full` mode for bootstrap and refresh. All artist MBIDs in the snapshot are eligible automatically, and recordings and release groups follow the same entity and validation rules. [Import scope decision](../project_context/decisions/0009-catalog-import-scope.md)

**Transform.** Stream verified compressed files from temporary disk. Decode the release archive with bounded xz threading and pass complete release lines to normalization processes in bounded batches. Append selected song occurrences in source order to MBID partitions on job scratch. Reduce one partition at a time and split skewed partitions to bound memory. Keep the earliest selected song payload and choose artwork independently. Finalize its credits before scanning artists. Stage artists and albums in SQLite and load both before the song partitions. Track input, included, rejected and emitted counts by entity type. Use the search component's preparation step so import and query normalization stay aligned. [Staging decision](../project_context/decisions/0026-partitioned-recording-staging.md)

**Retry and retention.** Record mode and any subset allowlist revision. Skip a published input with the same snapshot, mode, applicable allowlist revision and pipeline version. Coordinate competing Jobs with the database lock. Retry transfers from their saved byte offset and verify the entire archive before reading it. The local host cache survives Job replacement. GKE retains partial bytes for transfer retries inside the pod. Job cleanup reclaims production scratch, so a replacement GKE Job starts with an empty volume. Keep manifests, pipeline version, counts, validation reports and status. Exact historical replay depends on continued access to the dated source. [Transfer recovery decision](../project_context/decisions/0020-resume-snapshot-downloads.md)

**Develop in isolation.** Run both modes on tiny local fixtures. Exercise an added artist, a new recording by a listed artist, a collaborator's unrelated recording, missing or empty subset configuration, and a failed import followed by a retry. A second run of the same successful input must leave the active generation unchanged. Size disk and runtime from measured runs, including source scan costs in subset mode and peak candidate and index sizes in full mode.
