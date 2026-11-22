# Current status

**Last reviewed on November 21, 2026.**

## Workspace

Local Supabase can replay the catalog and search migration and load the MusicBrainz seed. The seed publishes 34 release groups and editions, 436 recordings, and 56 credited artists. The v1 search RPC supports exact, literal prefix, full-text, and single-token trigram matching. The Flutter starter targets Android, iOS, and web and pins Flutter 3.50.0 with Dart 3.14.0. The snapshot importer and deployment workflows are planned. [Local Supabase setup](../supabase/README.md) · [Search contract](../contracts/search/README.md) · [Client setup](../apps/client/README.md)

## Suggested first milestone

Connect the Flutter search screen to the running local RPC. Verify that an anonymous user can search and open the correct MusicBrainz page. Then build the snapshot worker and validate candidate publication and recovery against a larger subset. [Acceptance criteria](../project_plan/acceptance.md)

The planned worker has two modes. Development and fixture tests require a nonempty artist allowlist in `subset` mode. Production uses `full` mode for its initial import and weekly refresh, so new artist MBIDs are eligible automatically. [Import scope decision](decisions/0009-catalog-import-scope.md)

## Verification and open choices

- Local `supabase db reset` applied the bootstrap migration and loaded the seed. `supabase migration up` added strict JSON argument validation. `task supabase:test supabase:smoke` passed 23 pgTAP checks and the anonymous HTTP smoke test. Both schemas passed the contract check. All 14 shared YAML cases passed through the SQL function as `anon`, and the anonymous HTTP endpoint rejected all seven malformed requests.
- All nine locked tools installed and ran their version commands on Apple Silicon macOS. The missing-tool check failed as expected against an empty tool store. The Linux install is covered by the GitHub Actions workflow and has yet to run there.
- The Flutter starter passed analysis and a web build in a temporary copy using Flutter 3.47.9 and Dart 3.13.7. Use the pinned SDK to resolve dependencies, generate the lockfile, and repeat verification.
- Tune SQL plans, ranking weights, import batch sizes, and resource requests using representative measurements.
- Pick the managed Supabase region after checking availability and measuring latency. The initial GKE region is `us-central1`. [Cloud plan](../project_plan/cloud-infrastructure.md)

## Updating this handoff

Replace completed or stale entries with the current milestone, concrete changes and locations, commands run and their results, material blockers, and the next useful step. Link to durable decisions when they explain how to proceed.
