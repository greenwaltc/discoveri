# Catalog database

Managed Supabase PostgreSQL stores the music metadata needed for search. A **generation** contains all eligible records from a snapshot for its configured import mode. Production covers the full eligible catalog, while development and testing can use a bounded artist subset. MBIDs identify entities across generations. A generation ID identifies which version of the data a reader sees.

| Area | Contents | Access |
|---|---|---|
| Catalog | Artists, recordings, Album/EP release groups, aliases and credited artists keyed by MBID and generation | Import and search preparation |
| Search | Prepared documents, indexes and a read interface for the active generation | Public RPC through limited grants |
| Staging and ingestion | Candidate rows, source manifests, run state, active generation and publication times | Worker and operators |
| Auth and application data | Supabase-managed identities and future user-owned rows | User-scoped policies independent of catalog refresh |

One song represents one recording, even when it appears on multiple releases. One album represents a release group, even when it has multiple editions. Preserve artist credit order and spelling. A single's recording can appear in Songs. Its release group falls outside the Albums category.

## Publication contract

1. Open a candidate associated with the input manifest, pipeline version, import mode and any applicable allowlist revision. Bulk-load scoped rows and build their search documents and short-prefix winners through the [search component](search.md).
2. Mark it ready only after checks pass for unique entity keys, valid relationships, expected counts and working search indexes. An empty group blocks publication. With the same mode and allowlist digest as the active predecessor, a count drop greater than 20% in any group also blocks publication. [Count validation decision](../project_context/decisions/0010-snapshot-coverage-and-counts.md)
3. Under a database lock, publish by switching the active-generation pointer and recording success in one transaction. A read must resolve all three groups against the same generation. Concurrent or stale jobs must never replace a newer catalog.
4. Keep the displaced generation available for **48 hours**. A rollback switches the pointer to that validated generation. Search documents and their associated prefix winners stay available during retention. Run expiry cleanup independently of the weekly import, checking that a candidate for deletion is still inactive. Future user references use stable entity IDs.

Load JSON batches of up to 2,000 entities by default. The worker can also COPY typed batches into a session-local table. The guarded merge validates the candidate is loading, writes entities and their ordered credits in one transaction, and clears the temporary input at commit. Both transports use the same publication contract. The relational worker records COPY receipts by source range, seals the completed load and resumes search preparation from committed ranges after an interruption. [Publication recovery](relational-publication-recovery.md) [Bulk-loading decision](../project_context/decisions/0027-catalog-bulk-load.md)

**Develop in isolation.** Apply migrations to local Supabase. Seed two tiny generations with an artist rename and a removed recording. Verify that a failed load leaves the first visible, a successful switch exposes exactly the second, and rollback restores the first. Test client privileges against both generations. Measure peak space with both copies, indexes and staging present.
