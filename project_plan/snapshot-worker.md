# MusicBrainz snapshot importer

The Python worker in `services/catalog-worker/` turns MusicBrainz metadata into rows for the [catalog publication contract](catalog.md). Build one CLI and one Docker image. Invoke it as a one-off Job for bootstrap and as a CronJob every **Sunday at 03:00 America/Denver**. Both use the same import path.

```mermaid
flowchart LR
    A["Pin complete snapshot"] --> B["Verify and stream JSON"]
    B --> C["Filter and load candidate"]
    C --> D["Build search documents and validate"]
    D -->|pass| E["Publish and release temporary disk"]
    D -->|fail| F["Record failure and keep current catalog"]
```

**Inputs.** Select the latest complete dated set of entity dumps. Record URLs, checksums and snapshot identifier before loading. Start with artist, recording and release-group JSON. Inspect sample records for aliases, credits and relationships, adding a corresponding entity file only when needed. Select a version-controlled list of artist MBIDs spanning familiar and obscure artists, collaborations, alternate names, non-Latin scripts and live recordings. Include associated recordings, albums, EPs and the credited artist records needed to resolve them. [MusicBrainz datasets](https://metabrainz.org/datasets/postgres-dumps)

**Transform.** Read compressed files incrementally on temporary disk. Preserve display text and stable MBIDs, deduplicate repeated entity references and emit typed rows in batches for the candidate generation. Track input, included, rejected and emitted counts by entity type. Use the search component's preparation step so import and query normalization stay aligned.

**Retry and retention.** Skip an already published snapshot for the same subset and pipeline version. Coordinate manual and scheduled jobs with a database lock and disable overlapping scheduled runs. A retry may download again and replace incomplete staging. Keep manifests, pipeline version, counts, validation reports and status. Delete raw files after successful validation and publication, and reclaim abandoned scratch space after failures. Routine operation needs only temporary storage. An exact historical replay depends on continued access to the original snapshot.

**Develop in isolation.** Run the CLI against local input files and a fixture catalog. Cover duplicate credits, a missing relationship, a truncated download, a removed entity and replay after a crash. A second run of the same successful input must leave the active generation unchanged. Size disk and runtime from an actual import, including the cost of scanning full entity files for the subset.
