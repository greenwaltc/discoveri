# 0009. Use subset imports for development and full imports for production

**Status** · Accepted  
**Recorded** · 2026-11-21

## Context

A representative artist subset keeps development imports, database storage, and search indexes small. Production should pick up artists from each new MusicBrainz snapshot automatically.

## Decision

Use one importer with two explicit modes.

| Mode | Where it is used | Eligibility |
|---|---|---|
| `subset` | Development, fixture tests, and representative benchmarks | Require a nonempty, version-controlled YAML allowlist of artist MBIDs. Include the listed artists, recordings and Album/EP release groups credited to them, and any other artists needed to resolve those credits. |
| `full` | Production bootstrap and weekly refresh | Every artist MBID in the dated snapshot is eligible, including IDs that first appear in that snapshot. Include all eligible recordings and Album/EP release groups. Full mode requires no allowlist. |

In subset mode, a collaborator included to resolve a credit does not expand the selection to that collaborator's unrelated catalog. New recordings and release groups that qualify under the credit rule enter the next import automatically. Report allowlisted artists missing from the snapshot and resolve replacements only through verified MBID mappings. Missing or empty allowlist configuration fails subset imports.

Record the mode and, for subset runs, the allowlist revision in the import manifest and logical import identity. Both modes apply the same entity rules, validation, and atomic publication.

## Consequences

A subset can reduce database and index size while still requiring a scan of the full source files. Measure full-mode runtime, peak storage, and search performance on a production-sized rehearsal.

This decision replaces the production subset assumption in ADR 0003. The snapshot source, schedule, and temporary storage decisions in that record still apply. [Snapshot refresh decision](0003-musicbrainz-snapshot-imports.md) · [Publication decision](0004-catalog-generations.md) · [Worker plan](../../project_plan/relational-snapshot-import.md)

[ADR 0019](0019-snapshot-cache-and-jobs.md) adds a reusable local cache and an explicit full-mode development Job.
