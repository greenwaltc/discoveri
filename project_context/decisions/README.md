# Decision records

Each architecture decision record (ADR) captures one durable choice. The initial entries record decisions already reflected in the project plan. **Accepted** records describe agreed direction and may precede implementation.

| Record | Topic |
|---|---|
| [0001](0001-flutter-and-search-scope.md) | Flutter and the first release's search scope |
| [0002](0002-supabase-search.md) | Supabase PostgreSQL and the public search RPC |
| [0003](0003-musicbrainz-snapshot-imports.md) | Weekly MusicBrainz snapshot imports and temporary storage |
| [0004](0004-catalog-generations.md) | Atomic publication, isolation, and rollback |
| [0005](0005-gcp-infrastructure.md) | Pulumi with Python, shared GKE, and separate databases |
| [0006](0006-delivery.md) | Local verification, GitOps, and mobile releases |
| [0007](0007-host-toolchain.md) | Host-native development and pinned project CLIs |
| [0008](0008-yaml-search-contract.md) | YAML source files for the search contract |
| [0009](0009-catalog-import-scope.md) | Subset imports for development and full imports for production |
| [0010](0010-snapshot-coverage-and-counts.md) | Recording coverage and the per-group publication threshold |
| [0011](0011-mobile-up-client.md) | Mobile-up Flutter design |
| [0012](0012-flutter-sdk-selection.md) | Selecting the pinned Flutter SDK in Task workflows |
| [0013](0013-search-clear-and-row-labels.md) | Clear animation and result row subtitles |
| [0014](0014-component-configuration.md) | Component-owned configuration and dependency injection |
| [0015](0015-release-artwork.md) | Representative release covers in search results |
| [0016](0016-globally-ranked-search.md) | Globally ranked search and latency ceiling |
| [0017](0017-search-candidate-work.md) | Tier-by-tier search and generation-scoped short prefixes |
| [0018](0018-initial-database-baseline.md) | Initial database migration and sole ranked RPC |
| [0019](0019-snapshot-cache-and-jobs.md) | Signed snapshots, local cache, full-mode Jobs and GKE scratch |
| [0020](0020-resume-snapshot-downloads.md) | Byte-range download recovery and local Job cancellation |
| [0021](0021-local-iphone-https.md) | Session-scoped HTTPS for local iPhone debugging |
| [0022](0022-local-android-adb.md) | Local Android debugging over an ADB reverse port |
| [0023](0023-development-lifecycle-tasks.md) | Composed local development workflows and data-preserving teardown |
| [0024](0024-maintain-local-cleanup.md) | Keep local cleanup current as the stack evolves |
| [0025](0025-maintain-composed-workflows.md) | Keep composed Taskfile workflows current as components change |
| [0026](0026-partitioned-recording-staging.md) | Partition recording deduplication on job scratch |
| [0027](0027-catalog-bulk-load.md) | Original bulk loading and typed COPY decision |
| [0028](0028-relational-snapshot-prototype.md) | Prototype the weekly core snapshot import |
| [0029](0029-resumable-relational-preparation.md) | Resume relational search preparation from committed ranges |
| [0030](0030-relational-load-receipts.md) | Resume relational loads from committed COPY receipts |
| [0031](0031-core-catalog-import.md) | Use the core relational snapshot as the sole catalog source |

Use an ADR for a change that affects a public interface, component boundary, storage model, security policy, operating model, or another choice a future contributor is likely to revisit. Keep routine fixes and tuning in their implementation and Git history.

Copy the [template](template.md), use the next available four-digit number and a short filename, and add it to this index. Use **Proposed** for an open choice, **Accepted** for an agreed choice, or **Superseded** for a replaced one. Preserve the reasoning in an accepted record. When direction changes, add a successor, cross-link both records, and update the plan and interfaces affected by the change.
