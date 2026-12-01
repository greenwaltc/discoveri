# 0010. Validate snapshot coverage before publication

**Accepted · 2026-11-21**

The earlier archive layout split standalone recordings from release tracks. Include both and deduplicate editions by recording MBID.

Empty groups always fail. When mode and allowlist digest match the active predecessor, reject an indexed group count drop above 20%. Exactly 20% passes this guard. Use observed snapshot changes to evaluate threshold changes.

[Snapshot source decision](0003-musicbrainz-snapshot-imports.md) · [Publication decision](0004-catalog-generations.md) · [Catalog plan](../../project_plan/catalog.md)
