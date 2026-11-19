# Current status

**Last reviewed on November 18, 2026.**

## Workspace

The project plan, development standards, and monorepo scaffold are present. The empty Flutter client targets Android, iOS, and web and pins Flutter 3.50.0 with Dart 3.14.0. The root Taskfile covers client dependency setup, formatting, analysis, Chrome development, and web builds. The search RPC, catalog migrations, importer, and deployment workflows are planned. [Client setup](../apps/client/README.md)

## Suggested first milestone

Make one search work end to end on a laptop. Define deterministic request and response examples for exact, prefix, typo, and empty matches. Seed a tiny catalog in local Supabase, implement the search RPC, and connect the Flutter search screen. Verify that an anonymous user can get all three groups and open the correct MusicBrainz page. Then run the same search against a catalog loaded by the fixture importer. [Build order](../project_plan/README.md) · [Acceptance criteria](../project_plan/acceptance.md)

## Verification and open choices

- The Flutter starter passed analysis and a web build in a temporary copy using Flutter 3.47.9 and Dart 3.13.7. Use the pinned SDK to resolve dependencies, generate the lockfile, and repeat verification.
- Choose the remaining toolchain versions during implementation. Tune SQL plans, ranking weights, import batch sizes, and resource requests using representative measurements.
- Pick the managed Supabase region after checking availability and measuring latency. The initial GKE region is `us-central1`. [Cloud plan](../project_plan/cloud-infrastructure.md)

## Updating this handoff

Replace completed or stale entries with the current milestone, concrete changes and locations, commands run and their results, material blockers, and the next useful step. Link to durable decisions when they explain how to proceed.
