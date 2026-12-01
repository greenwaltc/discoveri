# Search and RPC

**Owns** preparing searchable documents, indexing, ranking and the public response contract. Version SQL in `supabase/migrations/` and store schemas and examples as YAML in `contracts/search/`. This component can be developed on a seeded local database.

## Public contract

Flutter calls `search_catalog_v2(query_text, result_limit = 15)` through Supabase RPC. The function returns one JSON object with one globally ordered results array. Use the checked-in schemas and cases for field definitions, input bounds and expected results. Apply the search migrations and verify anonymous v2 results and the ranking data in the target environment before distributing the updated client. Keep v1 available for earlier clients. [Search contract](../contracts/search/README.md)

## Preparing and ranking matches

Build documents for a specified [catalog generation](catalog.md) before it becomes active. Store the display values alongside normalized titles or names, artist credits and aliases. Give each document its generation, group, subtype and MBID. Joined credits and aliases are prepared once per import. Preserve the original spelling and accents for display.

| Input or match | Retrieval and ranking behavior |
|---|---|
| Exact normalized title, name or alias | Use an indexed lookup. V2 uses artist-name and official album evidence to resolve an exact collision. |
| Short input, such as `ra` | Read stored winners for selected two- and three-scalar prefixes. Use live exact and prefix matching on a miss. |
| Longer input, such as a title plus part of an artist name | Use indexed full-text candidates. V2 checks a final-word prefix after complete word matches. |
| Misspelled token of at least four characters | Include indexed `pg_trgm` similarity candidates. Exact matches outrank partial and fuzzy matches. |

Choose the best tier per entity and apply one global limit. V1 orders within each tier by MBID and type. V2 first scores eligible matches using artist/title evidence, phrase and proximity in the full-text tier, and word similarity in the typo tier. The contract defines entity-prefix, credit, full-text and fuzzy precedence. Resolve the active generation once per request. Configure an exposed, read-only RPC with explicit execution grants for anonymous and signed-in callers. The invoker RPC delegates retrieval to a fixed query owned by a read-only role. Each lookup is restricted to the active generation. Keep staging, candidate generations, worker procedures and private user data inaccessible to client roles, including through direct Data API requests.

Run tiers separately so weaker tiers can be skipped once the limit fills. Deduplicate identities within each tier and exclude previously selected identities before limiting. For prepared v2 longer queries, also group repeated media by canonical title, subtype, credited artist IDs and recording version flags. Store the top 20 for each short prefix with more than 20 matching normalized key rows. Only use stored results when both the trimmed and normalized text have two or three scalars. [Candidate decision](../project_context/decisions/0017-search-candidate-work.md) · [Canonical results decision](../project_context/decisions/0039-search-canonical-results.md)

**Ready when** the contract examples pass as a public caller, the short-input path avoids fuzzy scans, and representative queries meet the [acceptance targets](acceptance.md). Review actual query plans and tune field weights, index types and thresholds against the same benchmark corpus.

## Implementing the ranking changes

The approved v2 work has four handoffs for GPT-6.2 Sol at Extra High reasoning. Land guides 1–3 in sequence so each new branch starts from a `dev` containing its prerequisites. Each branch demonstrates its own effect on fixtures and a representative subset. Guide 3 owns the combined full-catalog preparation and client cutover. [Ranking decision](../project_context/decisions/0035-search-ranking-signals.md)

| Guide | Deliverable | Data work |
|---|---|---|
| [1. Artist and title](ranking/01-artist-title.md) | Combined complete-term match within an existing tier, plus the v2 RPC | Prepare separate, position-aware fields from catalog titles, aliases and ordered credits. |
| [2. Text quality](ranking/02-text-quality.md) | Phrase and proximity ranking, then better ordering within the typo tier | Reuse guide 1's fields and existing trigram candidates. Measure any additional index cost. |
| [3. Release context](ranking/03-release-context.md) | Official recordings and Album/EPs, requested versions, visible title qualifiers | Backfill the serving local catalog from its exact snapshot during implementation. Derive the same flags in future relational imports. |
| [4. ListenBrainz popularity](ranking/04-listenbrainz-popularity.md) | Outline for an optional tie-breaker using unique listeners | Separate offline enrichment. Bulk source, coverage, cost and ETL design are open. |

**Rules shared by the guides**

- **Checkpoint progress.** Keep the **Checkpoint progress** table in the guide you are following up to date. Mark a row **In progress** when you start it. As checks finish, record their results or link the evidence. Before pausing, note the next action and any blocker or database run ID needed to resume. Mark the row **Complete** once the checkpoint's checks pass and include the updated guide in that checkpoint's commit.
- **Git and resumption.** Inspect `git status --short --branch` first. Preserve unrelated edits. Create each named branch directly from `dev`. Resume an existing branch with `git switch <branch>`. At every completed checkpoint, stage only its files, run the listed checks, inspect `git diff --cached`, and commit. Name the signal and checkpoint in the subject. Record the checks, evidence location, next checkpoint, and any durable database run ID in the commit body. For a checkpoint whose output is a measurement or live operation, commit its concise report. On resumption, compare the guide's first unfinished row with the working tree, `git log --oneline dev..HEAD`, and the database receipts for long builds. Keep dumps, credentials and raw logs outside Git.
- **Compatibility.** Use a forward migration and parallel v2 contract cases. Both RPCs accept the v1 argument types, Unicode bounds and limits, expose the same payload and grants, and return one globally ranked list from one generation. Keep v1 semantics. V2 orders by the existing match tiers, applies signals **before** the per-tier limit, and ends with ascending MBID then type. Select each identity once. For two- and three-scalar input, preserve v1 order on cache hits and misses, including the existing normalization rules. Keep its cached prefix winners valid. [Contract](../contracts/search/README.md)
- **Building and rollback.** Use versioned, private preparations with durable progress. For a published generation, build alongside its current search data and atomically select a validated revision. Resolve generation and ranking revision consistently for the entire request. For an older generation lacking v2 preparation, serve the complete v1 ordering for that generation through v2. Retain the predecessor and its required ranking data for 48 hours. Keep automatic migrations on cold and warm start bounded; run bulk work explicitly. Trace changed tasks through shutdown and cleanup so durable progress survives. [Publication contract](catalog.md#publication-contract) · [Composed workflow standard](../standards/platform/local-and-images.md#maintain-composed-workflows)
- **Release evidence.** Compare each signal with its predecessor on identical judged queries, recording top-result accuracy, equally acceptable answers and specific regressions. After guide 1 adds version selection, use `task search:benchmark -- --condition steady --rpc-version v2` and `task search:benchmark -- --condition import --rpc-version v2`. The import run must overlap real index preparation and publication on a representative test catalog. Record endpoint version, dataset, date, client location, errors, client-dispatch-to-response p95 and peak build/disk costs. Require p95 ≤300 ms at 20 concurrent users in both conditions, preferably <200 ms, excluding debounce. Distinguish local evidence from hosted acceptance. [Acceptance procedure](acceptance.md) · [Testing standard](../standards/quality/testing.md)

**When to revisit.** If measured quality or throughput warrants Typesense, build its own documents and indexes from the published Supabase catalog. Flutter can use a restricted search key behind its repository interface. A Go API becomes useful when there is a concrete need for shared caching, per-user quotas, private-data aggregation or a backend abstraction.

Reference: [PostgreSQL trigram matching and indexes](https://www.postgresql.org/docs/current/pgtrgm.html).
