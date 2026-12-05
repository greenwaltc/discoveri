# Canonical search qualification record

**December 5, 2026**

The local rehearsal used PostgreSQL 17.12 in Colima on the development Mac, with 4 VM CPUs and 8 GiB RAM. The core archive is `20261128-002205` and the canonical archive is `20261203-080003`. The [relevance corpus](musicbrainz-search-judgments.json) records their full digests. The implementation through `5fa8633` ran on disposable Supabase stacks. The retained source, which has 47,189,562 entities in generation 10, was queried read-only.

## Completed on fixtures

- The historical upgrade, canonical audit, subset import, mixed search, same-core activation, reader concurrency, rollback, and worker cleanup passed their disposable integration checks. The official canonical archive was verified and streamed against a small sample.
- Chrome opened a Flutter release connected to a disposable canonical database. Searching for `Bridge Live` returned `Studio Anchor`. Selecting it and searching for `Studio Anchor` still showed one selected item. The iPhone 17 Pro simulator on iOS 26.5 passed the Flutter integration test for the same flow. The normal debug APK on Android API 36 passed a manual smoke test after the emulator dropped its connection to the automated runner. Android also handed the result's MusicBrainz link to Chrome. [Smoke test instructions](../../apps/client/README.md#live-canonical-search-smoke-test)
- Two steady HTTP trials per version used the existing query mix at 20 concurrent local clients. Each trial completed 1,100 requests with zero unexpected responses. These numbers describe a synthetic fixture with a few dozen entities.

| RPC | Steady trial 1 p95 | Steady trial 2 p95 |
|---|---:|---:|
| v1 | 48.8 ms | 57.9 ms |
| v2 | 72.2 ms | 55.2 ms |

`task search:benchmark -- --condition steady --rounds 5 --rpc-version v2` ran with the disposable URL and public key. The second endpoint run used `--rpc-version v1`.

## Full-scale gate

Colima's virtual backing disk grew from **160 GiB to 300 GiB**. The running guest filesystem reported about **195 GiB free** after cleanup. Cleanup removed generated workspace builds, old benchmark extracts, disposable emulators, aged Docker build cache and dangling image layers. The Mac had **29 GiB free** before cleanup and **33 GiB free** at the end of verification. The four retained Docker volumes were still in use and PostgreSQL still reported generation 10 with the original migration ledger.

The retained database alone occupies **76 GB**. The Mac lacks physical capacity for even one additional full catalog copy. The full run also requires space for the new catalog alongside the retained copy, search indexes, WAL, and scratch files. Full-size upgrade, held-out relevance, steady and overlapping-import latency, Chrome submit-to-render sampling, and full catalog rollback remain unverified. [Full-size protocol](../../project_plan/musicbrainz-canonical-search.md#qualification-thresholds)
