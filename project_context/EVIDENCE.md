# Verification and historical checkpoints

Use the [current handoff](STATUS.md) for priorities. Open this page when a change needs prior verification or an implementation checkpoint.

The records below describe the previous implementation. Commit `23cbd88` contains its code and documentation.

## Catalog and search

- The retirement upgrade preserved the seeded active generation and anonymous results. Standard and kind fixture imports match five catalog fingerprints and 24 ordered RPC responses. Partitioned and heap-first integration, benchmark smoke and `dev:check` passed. Earlier fresh-baseline verification matched 95 ranked cases and errors. The seed has 34 release groups and editions, 436 recordings and 56 credited artists. `supabase:clear` yielded an empty RPC and `supabase:reset` restored all 526 entities. Older pre-baseline databases require a fresh database or an explicit reset after preserving needed data. Regression fixtures (`tests/fixtures/musicbrainz-relational/expected.json` at `23cbd88`) · [Baseline and seed](../supabase/README.md#initial-database-baseline)
- The importer ships two-thread bzip2 decoding, grouped full-mode aliases, narrow track staging and range-based text COPY. Heap-first indexing and the reverse credit index remain disposable experiments. The standalone prefix benchmark is separate from the production recovery builder. A real kind replacement resumed a transfer at byte 7,159,554. [Core benchmark](../tests/performance/2026-11-28-relational-import.md) · [Throughput results and commands](../tests/performance/2026-11-28-relational-throughput.md) · [Preparation design](decisions/0029-resumable-relational-preparation.md)
- A separate PostgreSQL 17.12 profile on 513,035 entities measured 25.70–28.16 s for the three search inserts at 4 MiB `work_mem`. Prefix grouping reduced 1.93 million pairs to 84,209 winners and wrote about 564 MiB of temporary blocks. At 64 MiB the inserts took 26.34 s and wrote about 237 MiB. Bulk-building both GIN indexes after document insertion at 64 MiB took 23.89 s total with the inserts. These are isolated timings. The optimized reader on a separate benchmark measured 30–33 ms steady and 49–58 ms during import at 20 clients. Search builder (`supabase/migrations/20261127000400_initial_catalog.sql` at `23cbd88`) · [Reader benchmark](../tests/performance/2026-11-27-search-candidates.md)

## Client and local tooling

- Disposable Colima testing covered real Supabase start, migrate, restart and stop, kind removal, Flutter cleanup, asset preservation and seeded anonymous search. Web and mobile launch entry points were substituted in that lifecycle check. All nine locked tools ran on Apple Silicon. A shell without startup files passed the toolchain, database smoke, search contract and component checks. [Local workflows](../project_plan/local-development.md#local-development-workflows)
- Android API 36 emulator testing covered launch, hot reload, close, uninstall and shutdown after a Pixel 7 lacked install space. A read-only emulator received seeded `Kid A` over a real ADB reverse rule, and the rule was removed. On iOS, a seeded `Kid A` query reached the iPhone 17 simulator. Host testing verified the Caddy proxy with the exported CA, proxy teardown, and both shell and Task-variable hosted overrides. Adding the iOS 26.5 simulator component fixed Xcode 26.5 build destination selection for an iPhone 17 simulator on iOS 26.0. [Android guide](../apps/client/guides/android-device.md) · [iPhone guide](../apps/client/guides/ios-device.md)
- The SDK launcher used `.local/flutter/` over an older global version and rejected an explicit Flutter 3.47.9 override before simulator boot. The web release build and Flutter checks passed. A seeded artwork request returned JPEG after two redirects. [SDK decision](decisions/0012-flutter-sdk-selection.md) · [Artwork decision](decisions/0015-release-artwork.md)

## Exact historical records

Commit `3a670a1eaeadcf3e7cb5fdb732170cb0b56e71a0` contains the full pre-compaction ADR texts, previous handoff and three former checkpoint guides. Read the needed path from Git without restoring files. The checkpoint guides include job IDs, commands, sample sizes, timings and outstanding checks as of that revision.

```sh
revision=3a670a1eaeadcf3e7cb5fdb732170cb0b56e71a0
git show "$revision:project_context/STATUS.md"
git show "$revision:project_context/decisions/0031-core-catalog-import.md"
git show "$revision:project_plan/relational-snapshot-import.md"
git show "$revision:project_plan/relational-import-throughput.md"
git show "$revision:project_plan/relational-publication-recovery.md"
```
