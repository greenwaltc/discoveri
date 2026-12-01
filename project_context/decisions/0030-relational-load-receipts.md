# 0030. Resume relational loads from committed COPY receipts

**Accepted · 2026-11-29**

Before COPY, persist source ranges, input counts, range width and projection version alongside snapshot, signed digest, mode and scope. Commit entities, credits, receipt and cursor together, including empty ranges. Resume the same identity and plan, rebuilding scratch when needed and skipping committed ranges. Seal from receipts and verified counts without reopening the archive once COPY completes.

Explicit legacy adoption verifies independently established counts, signed manifest and stored ordered credits. Audit method, digest, database login and time. Strict source-to-row reconciliation remains available. Both routes require search validation and atomic publication.

[Resumable preparation](0029-resumable-relational-preparation.md) · [Recovery commands](../../services/catalog-relational-worker/README.md#verify-and-operate)
