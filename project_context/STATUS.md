# Current status

**Last reviewed on November 19, 2026.**

## Workspace

The project plan, development standards, and monorepo scaffold are present. The empty Flutter client targets Android, iOS, and web and pins Flutter 3.50.0 with Dart 3.14.0. The root Taskfile covers CLI setup and checks, plus client dependency setup, formatting, analysis, Chrome development, and web builds. Mise pins the project CLIs for local use and the toolchain workflow. The search RPC, catalog migrations, importer, and deployment workflows are planned. [Toolchain setup](../project_plan/local-development.md#install-the-project-clis) · [Client setup](../apps/client/README.md)

## Suggested first milestone

Make one search work end to end on a laptop. Define deterministic request and response examples for exact, prefix, typo, and empty matches. Seed a tiny catalog in local Supabase, implement the search RPC, and connect the Flutter search screen. Verify that an anonymous user can get all three groups and open the correct MusicBrainz page. Then run the same search against a catalog loaded by the fixture importer. [Build order](../project_plan/README.md) · [Acceptance criteria](../project_plan/acceptance.md)

## Verification and open choices

- All nine locked tools installed and ran their version commands on Apple Silicon macOS. The missing-tool check failed as expected against an empty tool store. The Linux install is covered by the GitHub Actions workflow and has yet to run there.
- The Flutter starter passed analysis and a web build in a temporary copy using Flutter 3.47.9 and Dart 3.13.7. Use the pinned SDK to resolve dependencies, generate the lockfile, and repeat verification.
- Tune SQL plans, ranking weights, import batch sizes, and resource requests using representative measurements.
- Pick the managed Supabase region after checking availability and measuring latency. The initial GKE region is `us-central1`. [Cloud plan](../project_plan/cloud-infrastructure.md)

## Updating this handoff

Replace completed or stale entries with the current milestone, concrete changes and locations, commands run and their results, material blockers, and the next useful step. Link to durable decisions when they explain how to proceed.
