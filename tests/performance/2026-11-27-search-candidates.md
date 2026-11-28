# Search candidate optimization benchmark

Measured November 27, 2026 from the local host against a disposable Colima Supabase stack with PostgreSQL 17. Each active generation had 3,503 recordings, one release group and two artists. The existing worker fixture was expanded with 3,500 synthetic recording titles, alternating seven stems that included Rain Song, Radiohead and Kid A. The worker imported full catalogs in batches of 100.

The matched v2 runs used one generation before each measured import. The same nine queries ran through the public RPC at its default limit with 20 concurrent clients, four warm-up rounds, 16 measured rounds at steady state and 22 during imports. Worker timestamps confirmed that every import run spanned loading, preparation and publication. Timings are HTTP round trip from the host. The import p95 covers the whole read run. The legacy comparison came from an earlier run on the same active fixture with additional retained generations and 12 steady or 18 import rounds.

| Reader | Condition | Requests | Requests/s | Errors | Timeouts | p95 ms |
|---|---|---:|---:|---:|---:|---:|
| Prior v2 | steady | 2880 | 1728 | 0 | 0 | 22.9 |
| Prior v2 | import | 3960 | 882 | 0 | 0 | 53.4 |
| Optimized v2 | steady | 2880 | 1253 | 0 | 0 | 33.1 |
| Optimized v2 | import | 3960 | 754 | 0 | 0 | 57.6 |
| Optimized v2 | steady | 2880 | 1421 | 0 | 0 | 29.7 |
| Optimized v2 | import | 3960 | 900 | 0 | 0 | 48.8 |
| Prior v2 | steady | 2880 | 1317 | 0 | 0 | 31.6 |
| Prior v2 | import | 3960 | 915 | 0 | 0 | 45.5 |
| Grouped v1 | steady | 2160 | 104 | 0 | 0 | 363.4 |
| Grouped v1 | import | 3240 | 33 | 0 | 0 | 1205.4 |

The optimized v2 runs met the preferred 200 ms threshold locally. Aggregate latency varied across runs. Common short prefixes perform much less work in PostgreSQL, while sparse queries pay for separate tier statements. Representative staging remains the release check at 300 ms p95 in each condition.

## Per-query p95 in milliseconds

Each v2 cell gives the range across both matched runs, in steady and import conditions.

| Query | Prior v2 steady | Optimized v2 steady | Prior v2 import | Optimized v2 import | v1 steady | v1 import |
|---|---:|---:|---:|---:|---:|---:|
| `Kid A` | 23.0–27.1 | 25.7–30.3 | 35.0–41.7 | 36.5–51.7 | 393.0 | 1077.2 |
| `ra` | 23.9–27.8 | 23.9–26.6 | 39.5–46.9 | 37.5–42.7 | 330.2 | 1016.3 |
| `rai` | 24.1–29.1 | 21.2–28.6 | 37.5–41.7 | 38.1–44.4 | 312.8 | 942.0 |
| `Rain Song` | 20.5–27.8 | 24.9–29.1 | 34.8–42.1 | 38.1–45.6 | 335.3 | 1216.0 |
| `Björk` | 20.9–24.1 | 25.4–30.3 | 49.8–67.7 | 59.7–70.5 | 406.5 | 1287.8 |
| `Violator (Deluxe)` | 19.3–27.6 | 25.3–28.6 | 36.5–39.1 | 35.5–50.6 | 335.9 | 1211.8 |
| `Right Place` | 22.3–27.5 | 24.4–30.3 | 38.4–49.9 | 38.7–40.1 | 396.7 | 1172.0 |
| `Radiohed` | 25.7–45.0 | 41.3–50.4 | 56.9–65.1 | 59.0–74.1 | 381.4 | 1251.6 |
| `zzxqpk` | 22.3–25.0 | 25.9–28.8 | 51.1–61.5 | 53.5–63.8 | 371.7 | 1298.0 |

## PostgreSQL work and storage

- Nested plans for `ra` and `rai` took 15 entries from the primary key and hydrated 15 entities, without running the live tiers. The two lookups used six and three shared buffers before hydration. The corresponding prior queries used 155 and 567 buffers for combined retrieval and hydration. The cached path hydrated 15 rows using 60 more buffers per query.
- `Rain Song` had no exact hit and filled all 15 slots in the entity-prefix tier. The trace showed neither the credit, full-text nor trigram statements. Its exact and prefix statements used 9 and 493 shared buffers in the traced run. `zzxqpk` ran every eligible tier, including the full-text and trigram indexes. Each plan was captured with nested `auto_explain` on the disposable stack. The traced read and build operations stayed within memory.
- The fixture selected 15 prefixes and stored 300 winner rows per generation. The first run with the final indexes measured 131,072 table bytes and 344,064 index bytes across six retained cached generations. Physical allocation depends on retention and prior writes. Prefix insertion for one candidate took about 24 ms in the nested trace. Matched pipeline wall time without concurrent reads was 0.33 s before and 0.36–0.39 s after. With concurrent reads it was 0.45–0.50 s before and about 0.51 s after.

Use the [versioned workload](search_latency.py) and [acceptance procedure](../../project_plan/acceptance.md#performance-decision) on staging. Record import phases and retained-generation size there.
