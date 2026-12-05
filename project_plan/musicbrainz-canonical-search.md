# Restore MusicBrainz catalog search with canonical results

**Implementation guide for GPT-6.2 Sol, Extra High.** Cameron approved the identity, ranking, migration, and rollout decisions on December 4, 2026, including the choice to return a studio recording when a requested live recording redirects to it. Use this ledger for implementation and qualification.

## Outcome

One Supabase RPC per explicit search. Rank distinct MusicBrainz identities. Flutter preserves order and uses the resolved identity for display, links, selection and inference seeds. Unmapped music remains searchable. Qualification covers fresh install, populated upgrade, local imports and Flutter. See the separate [recommendation notes](recommendation-prompt.md) and [inference contract](../contracts/selection-inference/README.md).

## Starting evidence and source contract

| Owner | What to recover or inspect |
|---|---|
| Git history | Use `23cbd88`, the parent of removal commit `beb27ef`, as the donor. Use `git show 23cbd88:<path>` and `git diff --name-status 23cbd88 beb27ef` to inspect historical dependencies. Read the current tree before porting files. [Donor tree](https://github.com/greenwaltc/discoveri/tree/23cbd88) |
| PostgreSQL | The December baseline retains generation-scoped entities, ordered credits, editions, tracks, search keys/documents, prefix winners, ranking/context tables, and ingestion receipts. Its final section explicitly drops old functions. Restore required definitions and grants with **new forward migrations** after the baseline. Compare target indexes and signatures before applying historical DDL. [Baseline](../supabase/migrations/20261201000000_initial_catalog.sql) · [Migration history](../supabase/README.md) |
| Worker and operations | Recover the relational worker, scratch COPY schema, SQL projection, signed dump verification, preparation, publication, local recipes and integration tests as coherent units. Worker historically supported full and artist-scoped builds, durable ranges, replay and rollback. The archived runbook distinguishes core import from backfilling an existing generation. [Worker](https://github.com/greenwaltc/discoveri/tree/23cbd88/services/catalog-relational-worker) · [Source contract](https://github.com/greenwaltc/discoveri/blob/23cbd88/services/catalog-relational-worker/SOURCE.md) · [Refresh runbook](https://github.com/greenwaltc/discoveri/blob/23cbd88/docs/runbooks/relational-catalog-refresh.md) |
| Search and Flutter | Recover the two historical RPC contracts, their validation and their mixed-list ranking tests. Inspect the historical `catalog.discovery_hits` and `catalog.ranked_hits`, including their short-query paths. Adapt the historical Supabase repository to the current typed results, controller and inference client. [Historical contract](https://github.com/greenwaltc/discoveri/blob/23cbd88/contracts/search/README.md) · [Historical v2 SQL](https://github.com/greenwaltc/discoveri/blob/23cbd88/supabase/migrations/20261130000700_search_discovery.sql) · [Current client entry point](../apps/client/lib/main.dart) |
| Data and capacity | The handoff records core snapshot `20261128-002205`, generation 10, 47,189,562 entities and migration `20261201000000`. Treat these as recorded observations. Inspect the actual intended database before upgrade. The Linux server's reported free space does not establish available space on the database, Docker, WAL, cache, or scratch volumes. [Handoff](../project_context/STATUS.md) |

Use a dated, verified **core relational dump** and pin an independently dated **canonical archive** and its upstream SHA-256. The December 3 canonical directory, for example, published one `.tar.zst` plus digest files. Cache verified inputs for offline replay. Record the exact URL, digest, source timestamp or dump ID, core schema sequence, projection revision and subset scope. Check actual tar members, CSV headers or field order, delimiter, quoting and encoding against a bounded sample of the pinned artifact before implementing COPY. The core worker's signing procedure applies to the core manifest. Use the integrity material actually published for the canonical archive. [Dated archive example](https://data.metabrainz.org/pub/musicbrainz/canonical_data/musicbrainz-canonical-dump-20261203-080003/) · [Upstream dataset definitions and licenses](https://musicbrainz.org/doc/Canonical_MusicBrainz_data)

| Source file | Required fields | Use |
|---|---|---|
| `canonical_recording_redirect.csv` | `recording_mbid`, `canonical_recording_mbid`, `canonical_release_mbid` | Resolve the song identity and identify its representative release context. |
| `canonical_release_redirect.csv` | `release_mbid`, `canonical_release_mbid`, `release_group_mbid` | Identify the representative edition within the release group. The album identity remains the release-group MBID. |

Both mappings are CC0. The third file, `canonical_musicbrainz_data.csv`, supplies optional lookup metadata. This design needs only the two redirects and the independently imported core facts. Use current artist MBIDs and core merge information where an old MBID needs resolution. A core merge retires an identifier. A canonical representative can change while both recordings continue to exist. Preserve that distinction.

## Identity and ranking rules

1. **Artist** uses the current artist MBID. A shared name or alias creates search evidence for each artist. It never merges them.
2. **Album or EP** uses the release-group MBID. Multiple editions in one group yield one row. Distinct groups with the same title remain eligible. Use the validated representative edition where edition context is needed. Historical Album/EP release-group scope applies. Recordings released only on singles remain eligible songs.
3. **Song** uses the terminal canonical recording MBID for an applicable mapping, otherwise its own recording MBID. A self-map is valid. Verify whether the pinned data already maps directly to terminal targets. If chains occur, resolve them deterministically and test that applying resolution twice gives the same identity. A nontrivial cycle or conflicting destination for an in-scope source is a publication failure.
4. **Match on the source, display the target.** Preserve useful source titles, aliases, credit spellings and explicit version evidence for retrieval. Score a coherent source match. Combining a title from one variant and a credit from another must not invent a match. Keep the best supported match for each typed target across tiers. Repeated evidence adds no weight. Return the target's display name, subtype, ordered performer credit, MusicBrainz destination, and attributable release context. Omit unavailable optional fields. A matched live alias never supplies a live label or link for a studio target.
5. **Collapse before truncation.** Resolve before any candidate cutoff that can let duplicates displace distinct results, including cached short prefixes, internal tier limits and the final global limit. Precomputed group-aware candidates or ordered retrieval until enough distinct identities have been found are both acceptable if the tests and latency gates pass. A fixed multiplier on the result limit cannot guarantee correctness.
6. **Rank by query evidence.** Preserve historical text tiers and applicable v2 improvements, including exact artist intent, title/credit matches, aliases, phrase/proximity, eligible final-token prefixes and typos. Keep official/version context where it aids the match. Retire normalized-title/credited-artist identity grouping, raw edition-count boosts, artist discography-count boosts and the dominant-album early exit. Use deterministic typed-MBID tie-breaking. Same query, limits, and publication must yield a stable order.
7. **Preserve the wire boundary.** Restore `POST /rest/v1/rpc/search_catalog_v1` and `search_catalog_v2` with `query_text`, optional `result_limit`, default 15 and clamp 1–20. Preserve JSON types, validation, Unicode whitespace and 2–128 scalar handling from the historical contract. Keep v1/v2 text behavior where compatible with canonical output. Both must satisfy identity rules even at limits 1 and 20. The per-type 25-candidate diagnostic below is internal to evaluation.

## Execution and commit discipline

Choose the branch workflow for each unit of work at your discretion. You may work directly on the main development branch or create and check out an ancillary branch from it. If you use an ancillary branch, merge it back into the main development branch once the unit is complete and its acceptance checks pass.

Work in dependency order. Each checkpoint below represents a usable increment with its own tests, docs and suggested commit subject. At each exit, run the normal entry point, inspect the staged diff, update **this ledger in the same commit**, and commit only that checkpoint's changes. Preserve unrelated work. If a checkpoint contains two independently usable, verified changes, split them and record the additional commit subjects. If a migration needs a worker, seed, permission or caller update for that increment to work, land them together. A red suite, unusable task, dangling migration dependency, placeholder implementation, or test that relies on the next commit is an unfinished checkpoint.

Use `Pending`, `In progress`, `Blocked` or `Verified`. For each verified row record date, exact checks and result, measured values or evidence path, and commit subject. The subject identifies the commit without a self-referential SHA. Add earlier commit IDs on the next ledger update if helpful. Record any unverified gate and its blocker explicitly. Update the [handoff](../project_context/STATUS.md) when results change how another contributor should resume. Follow [AGENTS.md](../AGENTS.md), the [logging standard](../standards/quality/logging.md), [verification standard](../standards/quality/testing.md) and [composed workflow standard](../standards/platform/local-and-images.md).

| Checkpoint | Status | Verification, evidence and commit |
|---|---|---|
| 1. Historical search baseline | Verified | December 4, 2026. `task contracts:search:check` and `task search:integration` passed. Fresh seeded and populated disposable projects served both RPCs to both client roles. The populated generation 1 fixture kept its active pointer, retained search hit, catalog rows, constraints, existing indexes and table grants across migration `20261204000100`. Commit `9d2349e`, `Restore MusicBrainz search RPCs on the preserved catalog`. |
| 2. Relational import and recovery | Verified | December 4, 2026. `task relational:check`, `task relational:integration`, and `task relational:integration -- --kind --port-base 57340` passed. Disposable fixtures exercised full and subset publication, interrupted COPY and preparation, replay from receipts, the concurrent writer guard, RPC rollback, release-context backfill, scoped expiration and worker shutdown. Historical projection derives release context from edition and track rows in scratch. Later work can reopen the pinned dump for rows absent from the serving generation. Commit `Restore resumable MusicBrainz core catalog imports`. |
| 3. Frozen relevance benchmark | Verified | Pinned 100 held-out families and 13 reserve families. Both restored readers reproduced the same three-case seed benchmark twice. Recall@25 was 1.00 and MRR@15 was 0.8333 for both readers. Full-catalog comparison remains a qualification gate. [Judgment protocol and baseline](../tests/performance/musicbrainz-search-relevance.md). Commit `Pin canonical search judgments and a PostgreSQL baseline`. |
| 4. Canonical dump staging and audit | Verified | The disposable archive checks passed for checksum, self-map, many-to-one, chain, conflicts, missing targets, cycle and replay. The official December 3 archive streamed 7,924,257 recording rows and 5,811,103 release rows. The real Portishead sample resolved to its pinned recording. The audit leaves the served revision alone. Subset projection consumes the same verified archive during the publication workflow in checkpoint 5. [Staging runbook](../docs/runbooks/relational-catalog-refresh.md#stage-and-audit-a-canonical-revision). Commit `Import and validate versioned MusicBrainz canonical redirects`. |
| 5. Canonical search and atomic publication | Verified | `task search:canonical:integration` passed for both HTTP RPCs, the short-prefix path, distinct unmapped entities, and same-generation switch and rollback under concurrent reads. `task relational:integration` published a subset whose canonical target belonged to an artist outside the initial allowlist. Both RPCs served the target MBID and title. Commit `Resolve MusicBrainz search hits before ranking distinct results`. |
| 6. Flutter integration and default search | Verified | December 5, 2026. `task dev:check` passed 7 launcher checks, static analysis, and 16 Flutter tests. `task client:build:web` and a configured Chrome release build passed. Chrome at `http://127.0.0.1:58435` and the iPhone 17 Pro simulator on iOS 26.5 each returned one selected `Studio Anchor` after searches for the variant and representative through the disposable RPC on `http://127.0.0.1:51898`. The Android API 36 emulator passed the same flow at `http://10.0.2.2:51898` and handed the MusicBrainz link to Chrome. The Android check drove the installed debug APK after the automated runner lost its debugger connection. Commit `Use canonical MusicBrainz search results in Flutter`. |
| 7. Full-catalog qualification and handoff | Blocked | December 5, 2026. Both RPCs and Flutter passed on 3,956 real entities after the first audit found two target recordings missing from the November 28 core. The successful rehearsal excluded those two unjudged competitors. Both endpoints retained 96.57% Recall@25. V2 MRR fell from 0.4288 to 0.3636 on the sample. Full-size qualification and activation remain open. The Mac had 41 GiB free at the start of the rehearsal, and the next full trial needs a compatible archive pair. [Qualification record](../tests/performance/musicbrainz-canonical-qualification.md). Commits `Record fixture qualification and full-catalog storage limit`, `Fix role isolation in canonical relevance scoring`, and `Rehearse canonical search on a real MusicBrainz subset`. |

### Completed checkpoint specifications

Checkpoints 1–6 are verified in the ledger above. Use the [current RPC contract](../contracts/search/README.md), [worker source contract](../services/catalog-relational-worker/SOURCE.md), [refresh runbook](../docs/runbooks/relational-catalog-refresh.md) and [Flutter checks](../apps/client/README.md#live-canonical-search-smoke-test) for current procedures. Read the original checkpoint specifications with `git show d125914f4510dc49649c8a67d1d3d2a1ec99783f:project_plan/musicbrainz-canonical-search.md` when investigating a regression.

### 1. Restore the historical search baseline

Recover readers, indexes, grants, seed preparation and fixtures. Test both HTTP RPCs with both client roles on fresh and populated disposable databases. Preserve source data, grants and migration history. Keep an executable historical baseline.

### 2. Restore the relational import and its operating workflow

Exercise signed full/subset imports, offline replay, interrupted range recovery, concurrent publication, rollback, expiration and shutdown through the worker tasks. Preserve prior serving data during candidate work.

### 3. Freeze a relevance benchmark before changing ranking

Pin at least 100 held-out families, expected source and representative IDs, accepted alternatives and must-pass ranks. Preserve family splits and the unused reserve. Use submitted queries for acceptance. Compare the first 25 distinct identities of the intended type and score historical results at their actual mixed-list positions after mapping IDs. Repeat the baseline to check stability. [Benchmark](../tests/performance/musicbrainz-search-relevance.md)

### 4. Stage and audit real canonical redirects in PostgreSQL

Use pinned, verified archives and private typed COPY. Audit layout, checksums, replay, terminal mappings, target types and release groups. Include required subset dependencies from the same core. Reject missing in-scope recording targets and record optional release-context gaps. Report mapping counts and preserve the published revision on failure.

### 5. Serve canonical results and publish consistent revisions

Both RPCs and their fallback paths must resolve identities before cutoff. Serve only consistent generation/revision pairs. Rehearse fresh seed, populated cutover, concurrent reads and rollback between two audited revisions with distinct targets. Keep the previous ready pair when refresh fails.

| Required identity case | Observable result |
|---|---|
| Over 15 variants plus 14 other eligible identities | 15 distinct identities at limit 15. Also test limits 1 and 20 and cached/uncached paths. |
| Matching live alias redirects to studio recording | Both RPCs return the studio MBID, title and credit. The studio title finds the same target. |
| Two unmapped same-title recordings with identical credits | Both remain searchable. A self-map yields one result. |
| Same-name artists, covers and different same-title release groups | Each distinct eligible typed identity survives. |
| Multiple editions, an official single, or missing artwork | One row per release group, a valid recording and a usable row without artwork. |
| More variants without stronger evidence | Relative rank remains stable. Repeat queries preserve order. |
| Both RPCs across judged queries | Zero duplicates, nonterminal identities or mismatched display fields. |

### 6. Switch the normal Flutter search path

Use public Supabase settings and preserve RPC order, retry, clearing and stale-response suppression. Select by resolved typed MBID and send canonical facts plus optional direction to inference. Check one shared seed across variant and target queries, the typed link and inference omission rules. Exercise Chrome, Android and iOS plus tooling and web build.

### 7. Qualify the combined implementation at full size

**Commit:** `Record full-catalog canonical search qualification`

- Run the threshold protocol below. Before a full-size operation, identify the database and actual storage mounts, measure available CPU/RAM/disk, and account for both retained and candidate data, indexes, WAL, temporary files, verified archives and scratch. Use a designated local test destination. Reserve resets and destructive rehearsals for disposable copies. Record what the populated upgrade preserved. Benchmarking a subset or reporting the server's nominal free SSD capacity does not close this checkpoint.
- Exercise the real composed import or canonical refresh while search is under load. Wait for terminal status, confirm the published pair in the target database, and verify actual RPC results. Record peak disk use by volume, import duration, query plans for misses/slow cases, and recovery result. Inspect structured events for stage, failure reason, publication and elapsed time; keep free text, credentials and unbounded entity identifiers out of metric labels.
- **Pass:** both RPCs satisfy correctness and access checks, the normal client passes the listener flow, the full benchmark passes every gate below, and rollback is observed. Store the dated report with commands, input digests, commits, machine/network profile, sample sizes, baseline comparison and known limits. Link it from this ledger and the handoff. If a gate fails, record the failure, make the smallest completed corrective commit with a descriptive subject, and rerun affected gates. Use the qualification commit subject only for actual completed qualification.

## Qualification thresholds

These are local prototype acceptance targets set for this implementation. The donor's 300 ms figure measured HTTP RPCs. The previous sample produced import p95s of **339.9 ms and 230.4 ms** on two trials, so full-catalog behavior requires fresh evidence. [Historical measurement and workload](https://github.com/greenwaltc/discoveri/blob/23cbd88/tests/performance/2026-11-30-text-quality-ranking.md)

| Measure | Gate |
|---|---|
| Identity correctness and must-pass intent | **100%** of pinned must-pass cases satisfy their specified expected identities and rank bounds. Every identity matrix invariant holds. No exceptions for popularity, release count or missing artwork. |
| Held-out retrieval | Family-weighted **Recall@25 ≥95%** for identifiable, in-catalog intents, and at most **1 percentage point below** the historical baseline. Score 1 if any accepted target is in the intended type's first 25 distinct candidates, otherwise 0. |
| Held-out mixed-list rank | Family-weighted **MRR@15 ≥0.80**, and decline **≤0.02** from baseline. Score the reciprocal of the first acceptable rank in the actual mixed list, or zero if absent. Within each metric, average queries within a family first, then average families equally. Use unrounded values to pass/fail. |
| Coverage and regressions | Report raw counts and both metrics by type, obscure exact match, explicit version, same-title and alias/script slices. For any slice with ≥20 judged families, a Recall@25 decline **>5 percentage points** fails even if the aggregate passes. For smaller slices list every new miss and its cause. Report catalog gaps separately and keep the frozen denominator visible. |
| API latency and errors | On the full catalog, at **20 concurrent clients**, each endpoint achieves **HTTP round-trip p95 ≤300 ms and zero request errors**, both steady and during an overlapping import. Run **two measured trials per condition per endpoint** after warmup. Each trial passes individually. |
| Listener-visible latency | On a named reference client using local Chrome in a profile or release build, **submit-to-display p50 ≤250 ms, p95 ≤600 ms**, with zero failed expected-success searches, both steady and during import on the same machine/network profile. Measure at least **200 completed explicit submissions per condition** over the query mix. The timer ends on the first rendered frame containing the current results or genuine empty state. Measure Android/iOS launcher smoke results separately and record their environment. |

Use the same core snapshot, scope, public result limit, query mix and cache procedure for each comparison. Run bounded repeated searches with exact names, broad/common prefixes, edition-heavy matches, alias-only hits, mixed artist/title, typos and genuine empty results. Log per-query latency, sample counts, median, p95, errors, hardware, storage, client location and network round trip. Measure steady and import windows separately; corroborate import overlap with worker events. Use the historical driver as a starting point. Browser timing includes transport, decoding, state update and frame rendering. Artwork download completion is independent of the result list becoming usable.

Verify current task definitions. Run these checks from the repo root after their checkpoints land.

```sh
task contracts:search:check
task relational:integration
task relational:integration -- --kind
task dev:check
task client:build:web
task search:benchmark -- --condition steady --rounds 20 --rpc-version v2
task search:benchmark -- --condition import --rounds 85 --rpc-version v2
```

Repeat the benchmark with v1. The import flag labels a measurement window. Independently start a real test import against the benchmark destination and check its progress timestamps. Include equivalent documented commands for canonical staging, audit, activation, same-core rollback, measured Flutter submission and held-out scoring as those features land.

Run relevance checks first on fixtures, then on the representative subset, then on the full snapshot. Tune on tuning families. For a failed held-out gate publish the original outcome; evaluate any subsequent tuning on fresh reserved families as well. Quantify which expected items were absent from the catalog, missed retrieval, or lost final rank. Report the old and new result for the original symptom: how many **distinct expected entities** became visible when redirected variants stopped consuming the available slots.
