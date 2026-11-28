# Current status

**Last reviewed on November 28, 2026.**

## Workspace

Local Supabase has Taskfile commands for startup, status, migrations, reseeding by reset, and data-preserving shutdown. First initialization loads the MusicBrainz seed, which publishes 34 release groups and editions, 436 recordings, and 56 credited artists. A single initial migration defines the catalog and `search_catalog_v1`. Flutter displays its globally ranked results from the active generation, with a default of 15 typed hits. Search stops when stronger tiers fill the limit and reads prepared winners for common two- and three-scalar prefixes. The worker now runs from Kubernetes Job templates. Local kind supports cached full and subset refreshes. GKE overlays use job-owned scratch and separate maintenance credentials. The Catalog worker CI workflow builds, tests and publishes the image on main. Both cloud schedules start suspended. Hosted deployment awaits staging provisioning and the first approved digest. [Local Supabase setup](../supabase/README.md) · [Search contract](../contracts/search/README.md) · [Client setup](../apps/client/README.md)

## Next milestones

Provision staging, apply both migrations, supply the scoped login secrets and pin the tested image digest. Rehearse a full weekly refresh and validate GKE scratch reclamation before production promotion. [Catalog refresh runbook](../docs/runbooks/catalog-refresh.md)

Benchmark ranked search in staging at 20 concurrent users in steady operation and during an actual import. The ceiling is 300 ms p95, preferably below 200 ms. An existing development stack from the prior migration history needs a fresh database or a reset when its data can be discarded. [Initial database baseline](../supabase/README.md#initial-database-baseline)

Measure a complete snapshot scan with the development artist allowlist, including scratch space, import time and search latency during publication. Verify a representative imported catalog through the Flutter client. [Acceptance criteria](../project_plan/acceptance.md)

## Verification and open choices

- The root Taskfile has cold start, warm start, shutdown, cleanup, and composed database, import and check tasks. A disposable Colima test exercised real Supabase start, migrate, restart and stop, plus kind removal and Flutter cleanup. It verified seeded anonymous search after restart and kept the database volumes, snapshot cache marker and active Discoveri stack. The smoke test substituted web and mobile launch entry points, and `task dev:check` passed separately. Component changes now include a review and any needed updates for affected composed workflows. [Local development workflows](../project_plan/local-development.md#local-development-workflows) · [Composed workflow standard](../standards/platform/local-and-images.md#maintain-composed-workflows)

- Physical Android runs discover local Supabase and forward a device port over the selected USB or paired wireless ADB connection. A temporary read-only emulator returned HTTP 200 and seeded `Kid A` results through the real ADB rule, then verified its removal. Nine launcher tests, Flutter analysis and 14 Flutter tests passed. Physical Android handset and Wi-Fi pairing verification are pending. [Android device guide](../apps/client/guides/android-device.md)

- The physical iPhone task now discovers local Supabase and starts a scoped HTTPS proxy over Wi-Fi. A host test through Task retrieved the seeded `Kid A` result using the CA exported in the generated profile and verified that the proxy stopped after exit. Both shell and Task-variable hosted overrides passed. Flutter lists Cameron iPhone. Certificate installation and search on the phone are pending. Launcher checks, Flutter analysis and 14 Flutter tests passed. [Local iPhone setup](../apps/client/guides/ios-device.md)

- Verified local refresh cancellation and byte-range recovery on disposable kind. The replacement Job resumed at byte 1,048,581 and verified the complete archive. MusicBrainz returned HTTP 206 for a 16-byte range probe. The Supabase integration suite passed all 48 database checks. GKE scratch retains partial bytes for transfer retries within a pod. [Stop and resume](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

- Verified live archive progress through `kubectl logs -f` on disposable kind. A throttled transfer reported 2 of 3 MiB before the final chunk was released. All 14 worker tests passed in the image, including transfers with an unknown total. [Worker guide](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

- Disposable kind on Colima published a subset fixture and a full-mode fixture, preserved host archives across cluster recreation, replayed a published input with an archive removed, and rebuilt an empty Supabase database offline. The maintenance Job reported active catalog age. Both cloud overlays passed strict Kubernetes server dry-runs. The image verified the live November 25 signed upstream manifest, rejected a tampered fixture, and reused the 35,350,740-byte recording archive with network access disabled for the second read. All 48 pgTAP checks passed. A complete upstream scan, hosted image publication and GKE sizing remain unverified. [Local full import](../services/catalog-worker/README.md#run-a-full-musicbrainz-import-locally)

- Verified `task supabase:clear` on a disposable local stack. It replayed the schema with zero catalog entities, and the anonymous search RPC returned an empty list. `task supabase:reset` restored all 526 seed entities. [Local Supabase setup](../supabase/README.md)

- Fresh Supabase replay applied the single catalog migration and loaded the seed. The ranked RPC matched 95 previously captured results and errors. The contract checker, 46 pgTAP checks, anonymous HTTP smoke test, and worker import, rollback and expiry suite passed. Flutter analysis, 14 tests and the release web build passed. [Initial database decision](decisions/0018-initial-database-baseline.md)

- Nested plans confirmed a bounded short-prefix lookup and skipped weaker tiers. Matched local p95 for the optimized reader was 30–33 ms steady and 49–58 ms during import with 20 concurrent users. [Candidate decision](decisions/0017-search-candidate-work.md) · [Benchmark results](../tests/performance/2026-11-27-search-candidates.md)

- Release thumbnails are implemented and the local database is migrated. Seeded songs have artwork references immediately. Older imported songs acquire them on the next snapshot run. Worker integration, 34 local pgTAP checks, 10 worker tests, 14 Flutter tests, contract validation and the release web build passed. A live album thumbnail returned JPEG after two redirects. Visual verification on devices and public display rights remain open. [Artwork decision](decisions/0015-release-artwork.md)

- The [code design and configuration standard](../standards/engineering/design-and-configuration.md) applies across components. Hosted web builds read public configuration beside the bundle. The importer accepts a trusted mirror and a bounded batch size. Flutter analysis, 14 client tests and the web release build passed. Worker lint, types and nine unit tests passed. The disposable container suite passed 33 pgTAP checks and exercised publication, failure, retry, rollback and expiry on an alternate port range.

- Task recipes now select pinned Supabase, Python, and uv through mise, including for subprocesses. From zsh with shell startup files disabled, the toolchain check, Supabase status and smoke test, search contract check, worker checks, and Flutter analysis and tests passed. [Toolchain setup](../project_plan/local-development.md#install-the-project-clis)
- Verified the Supabase tasks on a disposable Colima stack. First start seeded the catalog, the migration task applied a pending migration, stop and restart preserved data, and reset restored the seed. All 33 pgTAP checks and the anonymous search smoke test passed after reset.
- `task worker:check worker:integration` passed five offline tests and 33 pgTAP checks. The integration suite now builds the production image, imports four song occurrences as three distinct recordings, and verifies all three search groups anonymously. A second container run with only one recording triggers the count guard and leaves the first generation searchable. The host CLI covers interruption, retry and rollback. [Approved coverage and count rules](decisions/0010-snapshot-coverage-and-counts.md)
- A repacked excerpt from the November 21 MusicBrainz dump published 17 recordings, one release group and three artists. A complete upstream scan and production sizing are pending.
- All nine locked tools installed and ran their version commands on Apple Silicon macOS. The missing-tool check failed as expected against an empty tool store. The Linux install is covered by the GitHub Actions workflow and has yet to run there.
- `task client:check client:test` passed analysis and ten tests, covering the clear transition, scroll reset, row subtitles and RPC adapter. The connected client also passed a web release build and launched on a disposable Android API 36 AVD. A live `Kid A` query on the iPhone 17 simulator returned the seeded Radiohead recording and album. Development run tasks read the local public settings automatically. [Search layout decision](decisions/0013-search-clear-and-row-labels.md)
- Client tasks now validate the `.fvmrc` pin and run Flutter and Dart from the same SDK. On this checkout they found the Git-ignored SDK at `.local/flutter/`. Setup, analysis and both tests passed with the older global Flutter still on PATH. An explicit override to Flutter 3.47.9 was rejected before simulator boot.
- The mobile tasks listed and booted installed devices. The Android APK built with the Gradle pins from Flutter 3.50.0. The existing Pixel 7 lacked install space, so a disposable Android API 36 AVD verified launch, hot reload, close, uninstall and shutdown. On iOS, Xcode 26.5 initially rejected the build destination. After installing its iOS 26.5 simulator component, `task client:run:mobile` built and launched Discoveri on the user's existing iPhone 17 with iOS 26.0.
- Tune SQL plans, ranking weights, import batch sizes, and resource requests using representative measurements.
- Pick the managed Supabase region after checking availability and measuring latency. The initial GKE region is `us-central1`. [Cloud plan](../project_plan/cloud-infrastructure.md)

## Updating this handoff

Replace completed or stale entries with the current milestone, concrete changes and locations, commands run and their results, material blockers, and the next useful step. Link to durable decisions when they explain how to proceed.
