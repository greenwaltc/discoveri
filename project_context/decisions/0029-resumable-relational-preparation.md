# 0029. Resume relational search preparation from committed ranges

**Accepted · November 29, 2026**

The relational importer seals its loaded candidate before preparing search data. It commits each bounded unit and its progress together. Documents and keys are divided by entity identity. Prefix summaries retain the exact count and strongest 20 identities for each prefix in each range. The final merge preserves global ranking and the short-prefix eligibility threshold.

Preparation writes stay private. Publication still changes the active pointer in one revision-checked transaction after validation. After a disconnect, the worker resumes the same sealed input under the import lock. Adoption of an older unsealed attempt requires reconciling its entities and ordered credits with the verified snapshot. This extends the atomic generation decision for the relational worker. [Atomic generations](0004-catalog-generations.md) · [Relational importer](0028-relational-snapshot-prototype.md) · [Recovery guide](../../project_plan/relational-publication-recovery.md)

[ADR 0030](0030-relational-load-receipts.md) extends recovery to committed COPY ranges and adds explicit legacy adoption with independent counts.
