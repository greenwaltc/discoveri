# 0009. Use subset imports for development and full imports for production

**Accepted · 2026-11-21**

Use one importer with two modes.

- `subset` serves development, fixtures and benchmarks. Require a nonempty checked-in YAML artist MBID allowlist. Include listed artists, their credited recordings and Album/EP release groups, plus credit collaborators. Collaborators introduce no unrelated catalog. Report missing artists and follow only verified redirects.
- `full` serves production bootstrap and weekly runs. Include every eligible artist, recording and Album/EP, including new MBIDs. Full mode uses no allowlist.

Include mode and subset allowlist revision in the manifest and replay identity. Both modes share validation and atomic publication. Subset saves catalog and index space even when it scans the full source. Measure full-run time, peak storage and search latency before rollout.

[Snapshot refresh decision](0003-musicbrainz-snapshot-imports.md) · [Publication decision](0004-catalog-generations.md) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`) · [ADR 0019](0019-snapshot-cache-and-jobs.md)
