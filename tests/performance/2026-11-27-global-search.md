# Local global-search benchmark

Measured November 27, 2026 on a disposable local Colima Supabase stack running PostgreSQL 17 with the first indexed ranked reader. Each active generation contained 2,003 synthetic recordings, one release group and two artists. The worker imported the same catalog contents with a new snapshot date in each import run, using full mode and batches of 100. Previous generations remained present.

Twenty host clients called local PostgREST using the publishable key. The reader had two warm-up rounds per user before each steady run. Measured runs used 12 rounds per user for steady reads and 16 for imports, with seven queries spanning prefixes, aliases, exact matches, typos and empty results. Every import run spanned a real prepare and publish. The reported p95 covers the entire read run.

| Run | Condition | Successful requests | Seconds | Requests/s | Errors | p95 ms |
|---|---|---:|---:|---:|---:|---:|
| 1 | steady | 1680 | 1.58 | 1066 | 0 | 35.0 |
| 2 | import | 2240 | 2.24 | 999 | 0 | 38.6 |
| 3 | steady | 1680 | 1.60 | 1049 | 0 | 36.9 |
| 4 | import | 2240 | 2.34 | 955 | 0 | 43.2 |

The staging acceptance run still requires a representative imported catalog and real network path. Use the [release benchmark procedure](../../project_plan/acceptance.md#performance-decision).
