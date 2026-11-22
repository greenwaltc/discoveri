# Python snapshot worker

One CLI in `services/catalog-worker/` and one worker image handle local files, bootstrap and weekly refresh. Keep argument parsing, configuration validation and exit codes at the entry point. The coordinator calls stages in order and records outcomes. A local fixture reader and a remote dump reader deliver the same logical input to transformation. Apply the [shared Python conventions](../engineering/implementation.md).

| Stage | Responsibility and acceptance condition |
|---|---|
| Resolve | Select one complete dated set of artist, recording, release and release-group dumps. Persist the snapshot ID, exact file URLs, expected checksums, import mode, applicable allowlist revision and pipeline version before loading. An incomplete date cannot be combined with another date. |
| Read | Stream the compressed input using bounded buffers and run-owned temporary disk. Check transfer completion and checksums before accepting data for publication. Read only expected entity members and handle invalid records with a reason and count. |
| Transform | In `subset` mode, include listed artists and eligible records credited to them. Include additional artists needed to resolve those credits without using them to select more records. In `full` mode, include all eligible artists and records in the snapshot, including new artist MBIDs. Keep original spellings, join phrases and credit order. Deduplicate entities and repeated references without collapsing distinct ordered credit positions. |
| Load | Emit typed rows and bulk-load parameterized batches scoped to the candidate. Count input, included, rejected and emitted records by type. Bound memory across the entire scan, including lookup and deduplication structures. Choose batch size from measured throughput, memory and retry cost. |
| Finish | Invoke the search component's candidate builder and the catalog's validation and publication operations. A missing required relationship, bad checksum or unexplained count loss blocks readiness. Record the validation report and final status even when publication fails. |

Keep JSON parsing tolerant of additional fields while validating required identifiers, types and relationships. A source schema change that invalidates an assumption must surface with the file, entity type and failure reason. Prefer a synthetic record or a minimal attributed excerpt for tests. Record source provenance and applicable dataset terms when adopting a dump or adding fields. [MusicBrainz JSON data dumps](https://musicbrainz.org/doc/Development/JSON_Data_Dumps)

Validate the mode before downloading. Reject missing or empty subset allowlists and report listed MBIDs that are absent from the snapshot. Resolve replacements only through verified MBID mappings. Use the same validation and publication operations in both modes. [Import scope decision](../../project_context/decisions/0009-catalog-import-scope.md)

## Retry and resource ownership

- Identify a logical import by snapshot, mode, applicable allowlist revision and pipeline version. Give each attempt its own run ID. A previously published logical import is a successful no-op, including after a lost success acknowledgement. Serialize competing manual and scheduled imports with a database lock. Verify lock lifetime against the connection mode and keep the final publication guard in the database.
- Retry transient network or connection errors with bounded backoff, deadlines and an attempt limit. On reconnection, recover durable run state before repeating writes. Replace or resume only the failed attempt's staging under the lock. Treat deterministic validation errors as failures requiring changed input or code.
- Keep manifests, counts, durations and validation outcomes for diagnosis. On success remove raw files after publication. On failure close resources, record the outcome and reclaim abandoned run-owned scratch space. Abrupt termination must leave a recoverable private candidate. Historical replay requires the recorded source to remain available.

Run the real CLI twice on the same fixture, simulate interruption before publish and retry after a committed publish. Verify active IDs, counts and exit status. Include truncated input, malformed data, duplicate credits, unresolved references and removals between snapshots. Measure full-file scanning time and scratch usage even when the subset is small. [Worker plan](../../project_plan/snapshot-worker.md)
