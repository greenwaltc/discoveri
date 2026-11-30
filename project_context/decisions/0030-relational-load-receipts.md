# 0030. Resume relational loads from committed COPY receipts

**Accepted · November 29, 2026**

Before the first destination COPY, record the projected source ranges, input counts, range width and projection version. The run already records the snapshot, signed archive digest, mode and scope. Commit the entity and credit merge, receipt and next range together, including empty ranges. Resume against the same source identity and plan. Recreating scratch may require reading the archive again, but committed ranges stay out of the COPY stream. Once all ranges are committed, seal from the receipts and verified database counts without opening the archive.

A legacy run from before receipts can be adopted explicitly with independently established counts and the signed snapshot manifest. Adoption checks entity totals and the consistency of stored ordered credits. The audit records the verification method, archive digest, database login and timestamp. This accepts evidence of a completed legacy load in place of full source-to-row equivalence. Strict source reconciliation remains available. Neither route exposes a candidate before search validation and atomic publication. [Resumable preparation](0029-resumable-relational-preparation.md) · [Recovery guide](../../project_plan/relational-publication-recovery.md)
