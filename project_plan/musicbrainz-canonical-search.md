# Restore MusicBrainz catalog search with canonical results

**Implementation guide for GPT-6.2 Sol, Extra High.** Cameron approved the identity, ranking, migration, and rollout decisions on December 4, 2026, including the choice to return a studio recording when a requested live recording redirects to it. This document defines future implementation and qualification. Every checkpoint starts pending.

## Outcome

A listener submits a title, alias, artist, or combination of terms. PostgreSQL finds the matching MusicBrainz records, resolves each to its display identity, ranks distinct identities together, and returns up to 15 by default. Flutter displays that order. Opening the row, selecting it, and using it as a recommendation seed all refer to the displayed entity. A hundred matching editions or recordings in one redirect group consume one result slot. Music with no redirect remains independently searchable.

Search works with a locally imported core dump and canonical dump. Explicit submission requires one Supabase RPC request. The implementation covers reproducible local imports, a fresh installation, a populated upgrade, and the Flutter client. The Elasticsearch roadmap, official Solr mirror, ListenBrainz popularity, streaming links, graph feedback, and resolving AI *output* to catalog entries are separate projects. The optional direction and the ten-result recommendation limit belong to inference. [Recommendation working notes](recommendation-prompt.md) · [Inference contract](../contracts/selection-inference/README.md)

## Starting evidence and source contract

| Owner | What to recover or inspect |
|---|---|
| Git history | Use `23cbd88`, the parent of removal commit `beb27ef`, as the donor. Use `git show 23cbd88:<path>` and `git diff --name-status 23cbd88 beb27ef` to inspect historical dependencies. Read the current tree before porting files. [Donor tree](https://github.com/greenwaltc/discoveri/tree/23cbd88) |
| PostgreSQL | The December baseline retains generation-scoped entities, ordered credits, editions, tracks, search keys/documents, prefix winners, ranking/context tables, and ingestion receipts. Its final section explicitly drops old functions. Restore required definitions and grants with **new forward migrations** after the baseline. Compare target indexes and signatures before applying historical DDL. [Baseline](../supabase/migrations/20261201000000_initial_catalog.sql) · [Migration history](../supabase/README.md) |
| Worker and operations | Recover the relational worker, scratch COPY schema, SQL projection, signed dump verification, preparation, publication, local recipes and integration tests as coherent units. The worker historically supported full and artist-scoped builds, durable ranges, replay and rollback. The archived runbook distinguishes core import from backfilling an existing generation. [Worker](https://github.com/greenwaltc/discoveri/tree/23cbd88/services/catalog-relational-worker) · [Source contract](https://github.com/greenwaltc/discoveri/blob/23cbd88/services/catalog-relational-worker/SOURCE.md) · [Refresh runbook](https://github.com/greenwaltc/discoveri/blob/23cbd88/docs/runbooks/relational-catalog-refresh.md) |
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
2. **Album or EP** uses the release-group MBID. Multiple editions in one group yield one row. Distinct groups with the same title remain eligible. Use the validated representative edition where edition context is needed. The historical Album/EP release-group scope applies. Recordings released only on singles remain eligible songs.
3. **Song** uses the terminal canonical recording MBID for an applicable mapping, otherwise its own recording MBID. A self-map is valid. Verify whether the pinned data already maps directly to terminal targets. If chains occur, resolve them deterministically and test that applying resolution twice gives the same identity. A nontrivial cycle or conflicting destination for an in-scope source is a publication failure.
4. **Match on the source, display the target.** Preserve useful source titles, aliases, credit spellings and explicit version evidence for retrieval. Score a coherent source match. Combining a title from one variant and a credit from another must not invent a match. Keep the best supported match for each typed target across tiers. Repeated evidence adds no weight. Return the target's display name, subtype, ordered performer credit, MusicBrainz destination, and attributable release context. Omit unavailable optional fields. A matched live alias never supplies a live label or link for a studio target.
5. **Collapse before truncation.** Resolve before any candidate cutoff that can let duplicates displace distinct results, including cached short prefixes, internal tier limits and the final global limit. Precomputed group-aware candidates or ordered retrieval until enough distinct identities have been found are both acceptable if the tests and latency gates pass. A fixed multiplier on the result limit cannot guarantee correctness.
6. **Rank by query evidence.** Preserve historical text tiers and applicable v2 improvements, including exact artist intent, title/credit matches, aliases, phrase/proximity, eligible final-token prefixes and typos. Keep official/version context where it aids the match. Retire normalized-title/credited-artist identity grouping, raw edition-count boosts, artist discography-count boosts and the dominant-album early exit. Use deterministic typed-MBID tie-breaking. The same query, limits, and publication must yield a stable order.
7. **Preserve the wire boundary.** Restore `POST /rest/v1/rpc/search_catalog_v1` and `search_catalog_v2` with `query_text`, optional `result_limit`, default 15 and clamp 1–20. Preserve JSON types, validation, Unicode whitespace and 2–128 scalar handling from the historical contract. Keep v1/v2 text behavior where compatible with canonical output. Both must satisfy identity rules even at limits 1 and 20. The per-type 25-candidate diagnostic below is internal to evaluation.

## Execution and commit discipline

Choose the branch workflow for each unit of work at your discretion. You may work directly on the main development branch or create and check out an ancillary branch from it. If you use an ancillary branch, merge it back into the main development branch once the unit is complete and its acceptance checks pass.

Work in dependency order. Each checkpoint below represents a usable increment with its own tests, docs and suggested commit subject. At each exit, run the normal entry point, inspect the staged diff, update **this ledger in the same commit**, and commit only that checkpoint's changes. Preserve unrelated work. If a checkpoint contains two independently usable, verified changes, split them and record the additional commit subjects. If a migration needs a worker, seed, permission or caller update for that increment to work, land them together. A red suite, unusable task, dangling migration dependency, placeholder implementation, or test that relies on the next commit is an unfinished checkpoint.

Use `Pending`, `In progress`, `Blocked` or `Verified`. For each verified row record date, exact checks and result, measured values or evidence path, and commit subject. The subject identifies the commit without a self-referential SHA. Add earlier commit IDs on the next ledger update if helpful. Record any unverified gate and its blocker explicitly. Update the [handoff](../project_context/STATUS.md) when results change how another contributor should resume. Follow [AGENTS.md](../AGENTS.md), the [logging standard](../standards/quality/logging.md), [verification standard](../standards/quality/testing.md) and [composed workflow standard](../standards/platform/local-and-images.md).

| Checkpoint | Status | Verification, evidence and commit |
|---|---|---|
| 1. Historical search baseline | Verified | December 4, 2026. `task contracts:search:check` and `task search:integration` passed. Fresh seeded and populated disposable projects served both RPCs to both client roles. The populated generation 1 fixture kept its active pointer, retained search hit, catalog rows, constraints, existing indexes and table grants across migration `20261204000100`. Commit subject: `Restore MusicBrainz search RPCs on the preserved catalog`. |
| 2. Relational import and recovery | Pending | — |
| 3. Frozen relevance benchmark | Pending | — |
| 4. Canonical dump staging and audit | Pending | — |
| 5. Canonical search and atomic publication | Pending | — |
| 6. Flutter integration and default search | Pending | — |
| 7. Full-catalog qualification and handoff | Pending | — |

### 1. Restore the historical search baseline

**Commit:** `Restore MusicBrainz search RPCs on the preserved catalog`

- Reintroduce the historical reader functions, required indexes/grants, YAML contract examples, runner and owning task. Keep an executable baseline for later comparison using the checkpoint commit or an isolated database. The Spotify client remains usable during backend development.
- Migrate both a fresh disposable database and a disposable populated copy of the current baseline. The current seed inserts source rows and an active pointer. Restore the preparation needed for seed search so that a fresh start can actually find known entities. Inspect retained preparation revisions and indexes before preparing a populated copy.
- Exercise real PostgREST requests with anonymous and authenticated credentials. Verify invalid argument types and nulls, Unicode edges, limits, empty success, aliases and mixed types, short cached/live paths, prepared v2 and the v1 fallback. Verify response ordering and artwork against historical fixtures. Check private tables and mutation functions are inaccessible to both client roles. Scope function execution and fix `search_path` for privileged readers.
- **Pass:** contract validation and HTTP fixtures pass on both endpoints. Before/after comparisons preserve the populated source rows, constraints, indexes and effective table grants except explicitly documented additions. Record the generation and baseline revision. The baseline migration and its applied history stay intact.

### 2. Restore the relational import and its operating workflow

**Commit:** `Restore resumable MusicBrainz core catalog imports`

- Port the relational worker, pinned toolchain/image, source verification and required ingestion/maintenance functions from the donor. Follow the call graph from scratch load through projection, receipts, preparation, publication and rollback. Check the actual archive schema sequence before accepting its layouts. Preserve raw entities, aliases, editions, track memberships, ordered credits, edition artwork context and scope semantics.
- Restore working local full/subset, offline replay, status, logs, cancellation, shutdown, expiration and disposable integration recipes. Include the configuration inventory, least-privilege worker/maintenance roles, external credential inputs, cleanup and docs in this increment. Keep volumes and verified caches across ordinary shutdown. Run subset experiments against a disposable destination because historical subset publication changes what search serves.
- **Pass:** run a small pinned fixture through the real worker and actual SQL publication functions in both modes. Query both RPCs after publication. Interrupt a load/preparation range and retry the same inputs. Check committed counts, no duplicate writes, valid credits and active generation during failure. Attempt concurrent publication, roll back to a retained generation, and verify the served result by HTTP. Check status and cleanup through the documented commands. Starting or scheduling a hosted job is outside this local verification.

### 3. Freeze a relevance benchmark before changing ranking

**Commit:** `Pin canonical search judgments and a PostgreSQL baseline`

- Parse only the needed records in `scripts/data/search-surface.json` with a local parser. Retain the existing family splits. The planning checkout has 644 tuning families and 187 held-out families across the full fixture. Select at least **100 distinct held-out families** with resolvable ground truth on the full evaluation snapshot. Use a bounded stratified subset for fast development. Include obscure exact matches, ambiguous artist names, same-title recordings, edition-heavy albums, explicit versions, alias/script variants and mixed types.
- Pin source MBIDs, expected representative MBIDs for the selected dump, acceptable ranks/alternatives and a short reason. Establish expected identities from core records and independent inspection of redirect rows, including real examples of a non-self redirect and a verified missing mapping. Supplement with synthetic edge cases. Store judgments separately from provider observations. Record true catalog gaps and ambiguous/unjudged requests before scoring. Document the denominator per type and slice. Preserve an untouched reserve of families if further tuning becomes necessary.
- Restore/adapt the evaluation runner. Instrument the actual candidate path to observe the first 25 **distinct resolved identities of the intended type**, independently of the public result limit. For fair baseline scoring, map historical result identities to this same snapshot's representative IDs. Compute final-list ranks at the historical positions so wasted duplicate slots remain visible. A baseline-only diagnostic may extend retrieval internally for per-type recall. Run both systems on identical source entities, scopes, queries and judgments.
- Use `phase == "submitted"` for acceptance metrics. The fixture has 227 held-out submitted queries across 187 families at the planning checkout. Prefix strings from other phases can exercise explicitly submitted prefix requests in the diagnostic suite.
- **Pass:** reproduce baseline metrics twice with the same inputs and stable order. Freeze must-pass expected ranks before changing candidate retrieval. Keep held-out judgments out of tuning. Check in the runner, pinned judgments, input references and a compact baseline report. A small fixture run proves the runner works; the final gate uses the full catalog.

### 4. Stage and audit real canonical redirects in PostgreSQL

**Commit:** `Import and validate versioned MusicBrainz canonical redirects`

- Ship a complete operator workflow that fetches/verifies or reuses both pinned inputs and stages/audits a canonical revision for a core generation. Provide an offline path. Stream archive members into private typed staging with PostgreSQL COPY, keeping memory bounded. Persist the input identities, import receipts, counts and validation outcome. A reused core generation can receive a new canonical revision without reloading its raw relational data.
- Validate UUIDs, field layout, checksums, duplicate/conflicting rows, target types, terminal mappings, and release-to-group consistency. Repeated identical rows may be counted and collapsed. An absent recording mapping is a valid independent result. A present mapping with an unavailable in-scope recording target is an integrity failure. For a subset, pull required target records and their credit/edition dependencies from the same verified core snapshot; keep track of why those rows were included. A genuinely unavailable optional edition field may be omitted with its count recorded. Distinguish an out-of-scope release group, such as a single, from a contradictory group relationship.
- For a subset already in Postgres, backfill from its pinned core source if required dependencies were excluded. If compatible targets cannot be recovered from that source, report concrete IDs/counts and leave the old serving revision active. Pairing independently dated downloads by calendar proximity alone establishes no compatibility.
- **Pass:** the documented stage/audit command works on a small real sample plus fixtures for self-map, many-to-one, chain, missing row, target outside initial subset, unresolved target, checksum failure, conflicting rows and a cycle. A failed stage cannot change the active search. Replaying identical inputs is idempotent. Changing only the canonical digest creates a different candidate revision. Report source rows, self- and non-self maps, in-scope mapped/unmapped recordings, independent targets, missing targets and optional release-context gaps.

### 5. Serve canonical results and publish consistent revisions

**Commit:** `Resolve MusicBrainz search hits before ranking distinct results`

- Implement a generation-and-revision-scoped search projection. Retain evidence linking source text to its typed representative. Index lookups used by exact, prefix, full-text and fuzzy retrieval. Use the existing preparation workflow for derived documents, prefix winners and caches. Invalidate or rebuild every affected cache on a canonical-only revision change.
- Read one consistent catalog generation and canonical revision per request. Serving can begin only when mappings, searchable facts, target display rows and prefix data agree. Couple readiness validation and active pointer/revision selection transactionally with a guard against a competing publisher. After canonical cutover, every refresh must supply validated mappings; an unavailable or incomplete refresh leaves the last ready revision serving. Make a verified pair selectable on the preserved populated catalog as well as during a new full import.
- Adapt **both** RPC implementations and every fallback to the identity rules above. Change fixtures whose historical expectations intentionally hid unmapped records or favored edition count. Keep original baseline results in the benchmark evidence. Provide a usable canonical development seed for the normal local startup. Update the search contract, catalog standard, database guide and operating instructions, including canonical refresh, rollback and expiration of dependent revisions.
- Rehearse a populated upgrade in order. Stage and audit the first canonical revision while the baseline serves reads, build and validate derived search data, then switch readers and the selected revision together. An initialized deployment with zero validated revisions is different from a validated dump that contains zero applicable redirects for a given query. Cover both states in the tests. For the post-cutover rollback rehearsal retain a previously verified canonical pair.
- **Pass:** the identity matrix below passes via PostgREST and equivalent cached/uncached paths. While concurrent readers query during publish or rollback, each response belongs entirely to one valid pair. Stage two canonical revisions of the same core snapshot with different targets for one source; switch, observe the changed identity by HTTP, roll back and recover the first result. Prove raw tracklists, credits and source MBIDs stay intact. Prove valid unmapped rows still appear during normal operation.

| Required identity case | Observable result |
|---|---|
| More than 15 matching variants plus 14 other eligible identities | At limit 15 return 15 distinct identities including the representative once. Repeat with narrow and maximum limits. Duplicates cannot exhaust a candidate budget in any tested tier. |
| Only a live variant title matches and it redirects to a studio recording | Both RPCs return the studio MBID, title and performers. A query by the studio title yields the same target. |
| Two unmapped same-title recordings with the same credited artists | Both remain independently retrievable, even where the old media key would merge them. A self-map also yields one result. |
| Same-name artists, a cover by another artist, or separate same-title release groups | Each distinct eligible entity survives unless an applicable upstream mapping says otherwise. Type remains part of the identity. |
| Multiple editions of one album, a recording on a single, or missing artwork | One release-group row per album, valid recording identity for the song, and a usable result when artwork is unavailable. |
| Add many equivalent matching variants to one group | Unchanged relative order if the group gains no stronger text evidence. Repeating a query produces identical ordering. |
| Every returned row across every judged query and both RPCs | Zero duplicate typed identities, zero nonterminal recording identities and zero mismatches between displayed fields and the resolved entity. |

### 6. Switch the normal Flutter search path

**Commit:** `Use canonical MusicBrainz search results in Flutter`

- Wire `SearchRepository` to the v2 RPC using public Supabase connection settings. Reuse the existing HTTP/configuration ownership where compatible and keep inference's debug-only availability separate from catalog search. Preserve server order, explicit button/keyboard submission, stale-response suppression, retry, clear, mixed list and session selection. Map ordered credit display text faithfully, including join phrases. Preserve optional missing fields and artwork placeholders.
- Key selection by `(MusicBrainz, kind, resolved MBID)`. Use the appropriate MusicBrainz artist, release-group or recording URL and attribution. The inference request should use the displayed entity's independently sourced facts and existing omission rules. Preserve performer/writer distinctions and the optional direction. A version match cannot leak variant metadata into the prompt.
- Retire superseded runtime Spotify search code and its build credential path when callers are migrated. Keep the separately owned research collector and observations; check its instructions still work. Update launchers, Taskfile, root/client READMEs, local inventory, search/client plans, acceptance criteria and relevant standards. Record a new ADR and link superseded decisions to it. Search must work with Spotify credentials absent, inference disabled, and a public Supabase key. Mock data remains available through test injection.
- **Pass:** through the normal app entry point, select a variant search result, clear, select its representative from a second query and verify one seed. Open the typed MusicBrainz URL. Capture a recommendation request with a test double and inspect its canonical facts with and without direction. Test mixed order, errors, strict response handling and unavailable artwork. Run `task dev:check`, the affected build/launch tasks, and a real search against a local canonical RPC through Chrome, Android and iOS launch paths. Record actual devices or simulators, URLs by environment and outcomes without credentials. Local search must survive worker shutdown. A missing target platform remains an open verification item.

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

The donor's task names give the implementer concrete verification entry points to port or adapt. Check their current definitions before use. The workflow should support these checks from the repository root once their owning checkpoints land.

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
