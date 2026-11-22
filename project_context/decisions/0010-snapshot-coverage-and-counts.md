# 0010. Validate snapshot coverage before publication

**Status** · Accepted  
**Recorded** · 2026-11-21

MusicBrainz puts standalone recordings in the recording archive and released recordings inside release tracks. Read both and deduplicate by recording MBID across editions. [Snapshot source decision](0003-musicbrainz-snapshot-imports.md)

A checksummed archive can still omit eligible music. Compare each group's indexed count against the active predecessor when import mode and allowlist digest match. A drop greater than 20% blocks publication. Exactly 20% passes this check. Empty groups always fail. Compare future threshold changes against observed snapshot-to-snapshot counts. [Publication decision](0004-catalog-generations.md) · [Catalog plan](../../project_plan/catalog.md)
