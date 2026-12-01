# 0020. Resume snapshot downloads from a saved byte offset

**Accepted · 2026-11-27**

Key saved partial bytes by signed digest. Request the remainder with HTTP Range, validate the returned range and verify assembled SHA-256. Restart for a rejected range or corrupt prefix.

Local kind preserves partials through Job deletion and cluster recreation. Stop waits for the pod to exit. Relaunch the same dated snapshot. GKE scratch survives retries within a pod and is reclaimed on deletion, so a replacement cloud Job transfers afresh.

[Cache and Job decision](0019-snapshot-cache-and-jobs.md) · [HTTP range semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-14) · Worker guide (`services/catalog-relational-worker/README.md` at `23cbd88`)
