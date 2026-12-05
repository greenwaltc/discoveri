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

## Real catalog sample and Linux handoff

The Mac reported **41 GiB** free at the start of the real catalog rehearsal. `task search:canonical:subset` copied catalog rows by MusicBrainz ID from generation 10 under a read-only transaction and rebuilt search documents in a separate Supabase project. The sample includes the 100 held-out families, exact-name competitors, and required redirect targets and performer credits. It starts from already imported catalog facts. The checked-in relational fixtures exercise the signed core archive reader, scratch projection and resumable load separately. [Rehearsal commands](../../docs/runbooks/relational-catalog-refresh.md#rehearse-with-a-real-catalog-subset)

The first run refused publication. Two unjudged exact-name competitors redirected to recordings absent even from the retained core catalog. The archive checksum matched and the historical search stayed active through the attempted stage.

| Catalog recording | Source MBID | Target absent from the November 28 core |
|---|---|---|
| Sacred · Superfly 69 | `033e7b64-d0ad-4e85-836a-3936259800e5` | `645c26e2-f2e5-4b15-bdc6-765d55611520` |
| People Are People · Squealer | `2e5c1053-fe74-439e-ae15-4d201390438c` | `7ff9dcd8-0eb7-4e5b-8f1d-b6f4c756e3fa` |

The second run explicitly omitted those two competitors and kept all held-out judgments. It published **3,956 entities** (1,433 artists, 128 albums and 2,395 recordings). The official revision staged with **1,071 recording redirects**, **1,324 independent recordings**, and zero missing targets, conflicts or invalid paths. Both RPCs served the same canonical Portishead recording with anonymous and authenticated credentials. The Flutter release in the in-app browser kept one selected seed across `Portishead Biscuit` and `Biscuit Portishead`.

| Reader and mode | Recall@25 | MRR@15 | Must-pass failures |
|---|---:|---:|---:|
| v1 historical | 96.57% | 0.4514 | 0 |
| v1 canonical | 96.57% | 0.3576 | 0 |
| v2 historical | 96.57% | 0.4288 | 0 |
| v2 canonical | 96.57% | 0.3636 | 0 |

Each score repeated the same order across 118 submissions in 100 families. V2 ranks improved on 13 submissions, stayed the same on 81 and declined on 24. Adele’s `Make You Feel My Love` fell from rank 1 to rank 13. The sample deliberately includes exact-name competitors and omits most of the corpus. The absolute MRR and the change in MRR missed the full-catalog targets on this sample. `task search:relevance:smoke` now checks repeated canonical scoring alongside the historical baseline. `task relational:check`, `task relational:integration`, and the configured `task client:build:web` passed.

A single steady `task search:benchmark -- --condition steady --rounds 5` trial per endpoint sent 1,100 requests at 20 concurrent clients with zero errors. HTTP p95 was 32.7 ms for v1 and 37.3 ms for v2. These trials used the real sample without a concurrent import.

On Linux, verify storage on the actual Docker data, PostgreSQL, WAL, archive and scratch mounts. Pin a core snapshot and a redirect archive, and require an audit with zero missing targets before activation. The November 28 core and December 3 redirects cannot pass an unfiltered publication on the retained catalog. Version the relevance corpus for the compatible pair and recheck any changed identities before comparing readers on that same pair. Run the full relevance, load and rollback protocol in a disposable Linux destination before migrating the serving database. [Full-size protocol](../../project_plan/musicbrainz-canonical-search.md#qualification-thresholds)
