# 0020. Resume snapshot downloads from a saved byte offset

**Accepted · November 27, 2026**

The worker saves partial archive bytes on disk and keys the file by the signed manifest's digest. A retry requests the remaining bytes with an HTTP Range header. The worker validates the returned range and verifies the SHA-256 digest of the assembled file before use. A rejected range or a corrupt prefix triggers a fresh download.

The local kind cache retains the prefix across Job deletion and cluster recreation. The stop task targets a local refresh and waits for its pod to exit. Pin the same dated snapshot when relaunching. GKE uses the job-owned scratch from ADR 0019, which supports retry inside the running pod and is reclaimed on deletion. A replacement cloud Job starts a new transfer.

[Cache and Job decision](0019-snapshot-cache-and-jobs.md) · [HTTP range semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-14) · [Worker guide](../../services/catalog-relational-worker/README.md)
