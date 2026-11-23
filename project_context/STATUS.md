# Current status

**Last reviewed on November 22, 2026.**

## Workspace

Local Supabase has Taskfile commands for startup, status, migrations, reseeding by reset, and data-preserving shutdown. First initialization loads the MusicBrainz seed, which publishes 34 release groups and editions, 436 recordings, and 56 credited artists. The v1 search RPC supports exact, literal prefix, full-text, and single-token trigram matching. The Flutter starter targets Android, iOS, and web and pins Flutter 3.50.0 with Dart 3.14.0. The containerized snapshot worker publishes both subset and full imports. Deployment workflows are planned. [Local Supabase setup](../supabase/README.md) · [Search contract](../contracts/search/README.md) · [Client setup](../apps/client/README.md)

## Next milestones

Connect the Flutter search screen to the running local RPC. Verify that an anonymous user can search and open the correct MusicBrainz page. Measure a complete snapshot scan with the development artist allowlist, including scratch space, import time and search latency during publication. [Acceptance criteria](../project_plan/acceptance.md)

Run the importer and its disposable integration suite from the [worker guide](../services/catalog-worker/README.md).

## Verification and open choices

- Verified the Supabase tasks on a disposable Colima stack. First start seeded the catalog, the migration task applied a pending migration, stop and restart preserved data, and reset restored the seed. All 33 pgTAP checks and the anonymous search smoke test passed after reset.
- Local `supabase db reset` applied the bootstrap migration and loaded the seed. `supabase migration up` added strict JSON argument validation. `task supabase:test supabase:smoke` passed 23 pgTAP checks and the anonymous HTTP smoke test. Both schemas passed the contract check. All 14 shared YAML cases passed through the SQL function as `anon`, and the anonymous HTTP endpoint rejected all seven malformed requests.
- `task worker:check worker:integration` passed five offline tests and 33 pgTAP checks. The integration suite now builds the production image, imports four song occurrences as three distinct recordings, and verifies all three search groups anonymously. A second container run with only one recording triggers the count guard and leaves the first generation searchable. The host CLI covers interruption, retry and rollback. [Approved coverage and count rules](decisions/0010-snapshot-coverage-and-counts.md)
- A repacked excerpt from the November 21 MusicBrainz dump published 17 recordings, one release group and three artists. A complete upstream scan and production sizing are pending.
- All nine locked tools installed and ran their version commands on Apple Silicon macOS. The missing-tool check failed as expected against an empty tool store. The Linux install is covered by the GitHub Actions workflow and has yet to run there.
- The Flutter starter passed analysis and a web build in a temporary copy using Flutter 3.47.9 and Dart 3.13.7. Use the pinned SDK to resolve dependencies, generate the lockfile, and repeat verification.
- Tune SQL plans, ranking weights, import batch sizes, and resource requests using representative measurements.
- Pick the managed Supabase region after checking availability and measuring latency. The initial GKE region is `us-central1`. [Cloud plan](../project_plan/cloud-infrastructure.md)

## Updating this handoff

Replace completed or stale entries with the current milestone, concrete changes and locations, commands run and their results, material blockers, and the next useful step. Link to durable decisions when they explain how to proceed.
