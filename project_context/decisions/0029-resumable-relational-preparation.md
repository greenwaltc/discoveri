# 0029. Resume relational search preparation from committed ranges

**Accepted · 2026-11-29**

Seal input, then atomically commit each bounded search build unit and its progress. Range documents and keys by entity identity. Record exact key counts and strongest 20 identities per prefix per range. Merge with the original ranking and eligibility threshold.

Keep builds private, resume the same sealed candidate under the import lock, and revision-check the atomic switch after validation. Strict adoption of an unsealed legacy load compares entities and ordered credits with the verified source. ADR 0030 adds count-based adoption and receipts.

[Atomic generations](0004-catalog-generations.md) · [Relational importer](0028-relational-snapshot-prototype.md) · [Recovery commands](../../services/catalog-relational-worker/README.md#verify-and-operate) · [ADR 0030](0030-relational-load-receipts.md)
