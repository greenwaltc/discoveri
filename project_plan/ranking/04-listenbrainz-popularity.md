# 4. ListenBrainz listener popularity — planning outline

**Audience:** GPT-6.2 Sol, Extra High. **Status:** Outline only. The signal policy is approved. Selection of a bulk source and the design of a new ETL pipeline require further review before implementation starts.

Read [AGENTS.md](../../AGENTS.md), the [handoff](../../project_context/STATUS.md), the [ranking decision](../../project_context/decisions/0035-search-ranking-signals.md) and the [shared implementation and release rules](../search.md#implementing-the-ranking-changes). For a future authorized planning or implementation pass, create `dev-listenbrainz-popularity` from `dev` with `git switch -c dev-listenbrainz-popularity dev`. Resume on the existing branch from its latest checkpoint. **Commit the scoped work and evidence after every completed checkpoint.** The checkpoints below produce design evidence before work on a pipeline can begin.

## Checkpoint progress

When planning work starts, update this table in this guide as you work. Mark the current checkpoint **In progress** and record the last verified result and next action before pausing or when blocked. After its checks pass, mark it **Complete**, link the evidence, and include this guide in the same checkpoint commit. On resumption, start with the first unfinished row.

| Checkpoint | Status | Evidence and next action |
|---|---|---|
| 1. Source feasibility | Pending | |
| 2. Relevance and coverage | Pending | |
| 3. ETL and operations design | Pending | |
| 4. Decision to proceed | Pending | |

## Agreed signal

- Use all-time unique listeners for the exact recording, release-group or artist MBID. The popularity API exposes `total_user_count` and can return null for an unknown ID. A song uses its recording's own count. An Album/EP uses its release group's count. [ListenBrainz popularity API](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html)
- Normalize separately within the three entity types. A few capped bands settle close matches after text, credited-artist and version/release evidence, before the final identity tie-breaker. Missing coverage gives zero boost. Existing short-query ordering applies.
- Ingest dated aggregate data offline. Store counts and bands separately from text documents and pin the validated input used by each catalog generation. Weekly freshness is sufficient. During an outage, a generation can pin the last validated data or use neutral scores if there is none. Queries always read local data.

## Future planning checkpoints

1. **Source feasibility.** Identify a permitted bulk source providing all three measures. Verify schema, identifiers, aggregation period, availability, use terms, size and refresh cost. Distinguish what the batched API can demonstrate on a subset from what a full export actually contains. Deliver a source comparison with evidence and unresolved gaps. [ListenBrainz dump inventory](https://listenbrainz.readthedocs.io/en/latest/users/listenbrainz-dumps.html)
2. **Relevance and coverage.** Define a representative subset including low-coverage artists, new recordings, EPs and ambiguous titles. Compare guides 1–3 with and without proposed bands. Record coverage by type, null/zero behavior, top-result changes and regressions. Decide the band thresholds, normalization population and minimum gain that would justify the cost.
3. **ETL and operations design.** Establish ownership, input identity, refresh cadence, retry/resume units, storage/compute cost, preview and publication, retention, stale-input handling and rollback. Specify how one generation pins one dataset and band definition while a new input arrives. Estimate the cost of rebuilding bands independently of text indexes and running representative searches during enrichment.
4. **Decision to proceed.** Present the subset evidence, bulk-source feasibility, cost and open decisions for review. Only a subsequent approved implementation guide should specify the production schema, Job, manifests and rollout. Until then, guides 1–3 form a complete v2 release. [Acceptance criteria](../acceptance.md)
