# Decision records

Use this index when a change depends on an earlier decision or revises it. Open the record that owns that decision. An accepted decision can precede implementation.

**Current baseline.** [0040 Elasticsearch development baseline](0040-elasticsearch-development-baseline.md)

The entries below record earlier decisions. Legacy implementation paths can be inspected at commit `23cbd88`.

**Client.** [0001 Flutter and scope](0001-flutter-and-search-scope.md) · [0011 Mobile layout](0011-mobile-up-client.md) · [0012 SDK pin](0012-flutter-sdk-selection.md) · [0013 Clear and labels](0013-search-clear-and-row-labels.md) · [0015 Artwork](0015-release-artwork.md) · [0032 Session selection](0032-session-selection.md) · [0033 Shared cover art](0033-release-group-artwork.md) · [0036 Build profiles](0036-client-build-profiles.md)

**Search.** [0002 Supabase RPC](0002-supabase-search.md) · [0008 YAML contract](0008-yaml-search-contract.md) · [0016 Global rank and latency](0016-globally-ranked-search.md) · [0017 Candidate tiers](0017-search-candidate-work.md) · [0018 Database baseline](0018-initial-database-baseline.md) · [0035 V2 relevance signals](0035-search-ranking-signals.md) · [0038 Backfill activation](0038-activate-release-context-backfills.md) · [0039 Canonical results](0039-search-canonical-results.md)

**Catalog and importer.** [0003 Weekly snapshots](0003-musicbrainz-snapshot-imports.md) · [0004 Atomic generations](0004-catalog-generations.md) · [0009 Import scope](0009-catalog-import-scope.md) · [0010 Count guard](0010-snapshot-coverage-and-counts.md) · [0019 Cache and scratch](0019-snapshot-cache-and-jobs.md) · [0020 Transfer resume](0020-resume-snapshot-downloads.md) · [0029 Search preparation](0029-resumable-relational-preparation.md) · [0030 COPY receipts](0030-relational-load-receipts.md) · [0031 Core import](0031-core-catalog-import.md)

**Development and delivery.** [0005 GKE and Pulumi](0005-gcp-infrastructure.md) · [0006 GitOps](0006-delivery.md) · [0007 Host toolchain](0007-host-toolchain.md) · [0014 Settings](0014-component-configuration.md) · [0021 iPhone HTTPS](0021-local-iphone-https.md) · [0022 Android ADB](0022-local-android-adb.md) · [0023 Lifecycle tasks](0023-development-lifecycle-tasks.md) · [0024 Cleanup](0024-maintain-local-cleanup.md) · [0025 Composed tasks](0025-maintain-composed-workflows.md) · [0034 Local catalog destination](0034-local-catalog-destination.md)

**Superseded.** [0026 Recording staging](0026-partitioned-recording-staging.md) · [0027 Bulk loading](0027-catalog-bulk-load.md) · [0028 Relational prototype](0028-relational-snapshot-prototype.md)

Record durable interface, ownership, storage, security or operating decisions with the next numbered [template](template.md). Mark them Proposed, Accepted or Superseded. Link replacements in both directions and update the affected plans and interfaces. Keep routine tuning in code and Git history.
