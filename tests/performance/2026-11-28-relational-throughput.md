# Relational importer throughput experiments

## Reproduced control

The baseline used revision `44b961b` (implementation from `1827031`), scratch PostgreSQL 15.20, and Supabase PostgreSQL 17.12.0.000. The Apple Silicon Colima VM had four CPUs and 7.7 GiB RAM. Worker containers had a 3 GiB memory limit. The warm sample used 3,500 releases and 16,000 standalone recordings from cached JSON date `20261128-001001`. Its repacked 3,800,945-byte core archive matched the previous sample digest, `572cc5969c3704e17b3d64289de17e7be037ad99fe18f74b76e821607cae72f8`. The relational trials matched the five fingerprints across variants. [Core archive benchmark](2026-11-28-relational-import.md)

| Variant | Import time, median (range) | Median WAL | Steady RPC p95 range | Import RPC p95 range |
|---|---:|---:|---:|---:|
| Standard core | 16.61 s (15.24–17.69 s) | 236.2 MiB | 20.8–237.8 ms | 27.2–59.0 ms |
| Core with private GIN builds | 15.59 s (13.96–29.74 s) | 123.4 MiB | 12.0–504.3 ms | 19.3–381.5 ms |

Each variant ran two warmups and three measured imports with 20 local RPC clients. No RPC errors occurred. Some baseline trials exceeded 300 ms and variation was substantial. These measurements characterize the local control. Hosted acceptance requires its own representative test. Standard core phase medians were 0.76 s for scratch load and indexing, 0.11 s for projection setup, 3.18 s for destination loading including lazy projection, and 6.90 s for search preparation.

The relational fixture suites passed against the standard and partitioned schemas. The local results are in `.local/relational-throughput/control/run-c4fbc430`, and the relational control image ID was `sha256:aa3994429c4c77175f32535512c3afaed5bdaa18f8329de11d045b3385f41d69`. Reproduce using the [original benchmark commands](2026-11-28-relational-import.md#reproduce-locally) with a fresh disposable sample directory.

## Parallel bzip2 decoder

The sample builder takes a dated directory containing the public release and recording metadata archives as `MUSICBRAINZ_METADATA_DIR`. The larger sample used the first 9,000 releases and 96,000 standalone recordings from the cached JSON snapshot, repacked into a 12,563,398-byte core-format archive. It decoded to 39,116,800 bytes. All decoder runs matched SHA-256 `fb12615a148baa0db84326a8d35d80ee76f38a2ef28c8da0cad7355e9149e8c2`. All scratch runs matched counts in all 16 tables, including 193,569 recordings and 116,317 tracks.

Each variant ran three times on the four-CPU Colima VM, alternating order in fresh, network-isolated containers with a 3 GiB limit. Load timing starts after scratch PostgreSQL initializes and includes tar decoding, table COPY, indexing and ANALYZE. The separate decode timing streams all decompressed bytes through SHA-256. Both timings exclude compressed archive verification. Peak memory is the maximum observed for the whole container across scratch load trials, including page cache.

| Decoder | Decode median (range) | Scratch load median (range) | Median scratch CPU seconds | Peak container memory |
|---|---:|---:|---:|---:|
| Python bzip2 | 0.797 s (0.790–0.808) | 1.408 s (1.304–1.433) | 1.479 | 244.8 MiB |
| lbzip2, 1 thread | 0.601 s (0.580–0.605) | 0.887 s (0.877–0.899) | 1.207 | 216.9 MiB |
| lbzip2, 2 threads | 0.314 s (0.302–0.344) | 0.595 s (0.595–0.636) | 1.190 | 217.6 MiB |
| lbzip2, 4 threads | 0.191 s (0.185–0.260) | 0.681 s (0.622–0.772) | 1.259 | 229.0 MiB |

Use two threads in the worker image. Scratch load throughput was **2.37×** the Python control on this sample. Four threads led on decode alone. This comparison measures the scratch stage on the representative sample. The full archive, hosted import time and search latency are open. [Debian lbzip2](https://packages.debian.org/en/bookworm/lbzip2)

Generate the sample in a fresh directory, build the worker and run the benchmark from the repository root. Each run reads its inputs through a read-only bind mount.

```sh
sample=.local/relational-throughput/decoder-sample-fresh
mise exec -- python tests/performance/relational_import_sample.py \
  "$MUSICBRAINZ_METADATA_DIR" "$sample" --releases 9000 --recordings 96000
docker build -t discoveri-relational-throughput-decoder:local services/catalog-relational-worker
for stage in decode load
do
  for order in "0 1 2 4" "4 2 1 0" "1 4 2 0"
  do
    for threads in $order
    do
      docker run --rm --network none --cpus 4 --memory 3g --memory-swap 3g \
        -v "$PWD/tests/performance/relational_scratch_benchmark.py:/bench.py:ro" \
        -v "$PWD/$sample/core:/inputs:ro" \
        --entrypoint /worker/.venv/bin/python discoveri-relational-throughput-decoder:local \
        /bench.py /inputs/20261128-001001 "$stage" --fixture --threads "$threads"
    done
  done
done
```

Run the loop with a POSIX shell. The measurement records have `"status": "benchmark"`. Raw local output is in `.local/relational-throughput/decoder.jsonl`. To measure a signed cached archive, mount its parent directory, specify its dated subdirectory, and omit `--fixture`.

## Full-mode alias aggregation

The checkpoint 1 decoder image and the grouped-alias image read the same 9,000-release sample in three alternating trials per mode. The projection benchmark records setup, unordered COPY export into a discard sink, and a separate ordered fingerprint and execution plan for each entity type. Full mode exported 48,914 artists, 6,618 albums/EPs, and 193,569 recordings. The checked-in development allowlist exported 23 artists, 19 albums/EPs, and 1,168 recordings with this sample. Every per-group fingerprint matched across the trials.

| Mode | Before, projection setup and export | With grouped aliases |
|---|---:|---:|
| Full | 0.934 s median | 0.806 s median |
| Subset | 0.237 s median | 0.245 s median |

Use the benchmark command from the decoder section with stage `projection`, `--threads 2`, and the corresponding control or candidate image. For subset, mount `services/catalog-relational-worker/artists.yaml` and pass `--allowlist` with its container path. The files `.local/relational-throughput/run-alias.sh` and `.local/relational-throughput/alias.log` contain the local comparison and its plans.

## Narrow track COPY

The signed core snapshot `20261128-002205` supplied the first million rows of the track member. The derivative fixture contains all expected member headers and empty bodies for the other tables. Its SHA-256 is `0758778a915635ffdf59b67f9ae0586d6fbbf1d1a32b196e95affed50f4e357f`. All nine runs matched SHA-256 `010efb44eba9a316eb19e23ee21e5bce5b0439697179ef3b125a7d1f18145d68` for ordered recording/medium pairs, retaining duplicates.

| Track load | Median scratch time | Track heap bytes at end |
|---|---:|---:|
| Full width | 1.436 s | 159,490,048 |
| Direct two-column COPY | 1.258 s | 36,249,600 |
| Full width then a narrow PostgreSQL projection | 1.502 s | 195,739,648 |

Create the derivative with `relational_track_excerpt.py` in the worker image using the signed cache directory as read-only input. Use scratch benchmark stage `tracks` with `--fixture --threads 2`. For the third variant pass `--compact-track` to the full-width image. Local commands and results are in `.local/relational-throughput/run-track.sh` and `.local/relational-throughput/track.log`.

## Artwork by edition rank

With narrow tracks held constant, the edition-rank candidate matched the original artwork output and all other projected fields in three full and three allowlist trials. Median projection setup plus export was 0.806 s for the original sort and 0.792 s for edition rank in full mode. The subset medians were 0.260 s and 0.265 s. Retain the original query. The improvement on this cohort was about 14 ms across the whole full projection and came with another intermediate table and two indexes. Larger real joins could behave differently. The candidate image and raw plans are recorded by `.local/relational-throughput/run-artwork.sh` and `.local/relational-throughput/artwork.log`.

To rebuild the candidate, substitute the archived artwork SQL into a disposable copy of `projection.sql`, starting at `CREATE TEMP TABLE artwork AS` and ending before its unique index. Run scratch benchmark stage `projection` against both worker images. [Edition-rank SQL](relational_artwork_rank.sql)

## Short-prefix preparation

A disposable Supabase import supplied 504,534 search keys. Each trial copied into a fresh, candidate-only table with the production key columns and indexes. It reused the canonical winner statement or the sharded SQL. Every trial matched all 58,536 winner rows in both directions. A second fixture exercised the 20/21-key boundary, many aliases on one identity, exact and credit tiers, Unicode prefixes, tied MBIDs across groups, and winners concentrated in one shard.

| Prefix builder | Median time including ANALYZE | Median temporary blocks written |
|---|---:|---:|
| Canonical, before ANALYZE | 1.926 s | 32,045 |
| Canonical, after ANALYZE | 2.008 s | 14,831 |
| Sharded, after ANALYZE | 2.008 s | 3,130 |

ANALYZE corrected the estimate from 1,721 to 504,534 matching key rows. Sharding reduced temporary writes by about 90%. Retain the existing builder for the local workflow because neither alternative improved elapsed time on this cohort. Both remain candidates for a disk-constrained full-size rehearsal. The statement test used disposable temporary relations and measured build behavior independently of published RPC latency.

```sh
task relational:integration
mise exec -- uv run --locked --project services/catalog-relational-worker \
  python tests/performance/relational_prefix_benchmark.py \
  .local/relational-throughput/decoder-repack/20261128-001001 \
  .local/relational-throughput/prefix-fresh
```

## Private generation builds

Five local variants used the same 68,749-entity sample, with two warmups and three measured runs each. The old worker and all four updated-worker variants matched the five fingerprints in all 25 runs. The schema experiments used separate disposable databases.

| Variant | Median import (range) | Median WAL | Steady RPC p95 range | Import RPC p95 range |
|---|---:|---:|---:|---:|
| Original worker, standard schema | 14.48 s (12.71–16.23) | 235.6 MiB | 16.2–21.1 ms | 24.1–43.1 ms |
| Updated worker, standard schema | 22.51 s (15.49–23.83) | 238.5 MiB | 28.5–420.7 ms | 61.7–406.6 ms |
| Updated worker, GIN-only private build | 11.47 s (10.38–12.04) | 123.2 MiB | 21.3–1270.4 ms | 32.0–170.2 ms |
| Updated worker, heap-first private build | 10.73 s (9.11–13.52) | 94.1 MiB | 11.0–208.0 ms | 19.3–80.1 ms |
| Heap-first plus reverse credit index | 12.92 s (10.02–22.75) | 99.0 MiB | 10.3–224.0 ms | 18.0–357.0 ms |

No requests failed. Heap-first reused all prebuilt indexes after attachment. Combined analysis and attachment took 0.41–0.60 s in those three trials. Heap-first had the lowest observed WAL and the best latency range among the partition variants. Each experiment used the same input and query mix. The wide range in steady p95 warrants a focused worker comparison and repetition on staging before a schema rollout.

The run directory is `.local/relational-throughput/control/run-559c3a32`. It contains per-trial logs, WAL, destination size and exact RPC sample counts. Run the [relational benchmark](relational_import_benchmark.py) with `--variants control core partitioned heap heap-credit --control-image IMAGE --expiry`, where `IMAGE` is the checkpoint 0 worker image. To verify the heap-first migration against paired fixtures, run `task relational:integration -- --heap-first`.

### Expiry and reverse credit lookup

With one expired generation, one active generation, and other retained generations present, each unindexed variant reached the 20 s expiry timeout. The heap-first variant with the reverse artist-credit index completed in **2.91 s**. The lookup plan changed from a parallel sequential scan to an index scan on `(generation_id, artist_mbid)`. The index occupied 5.32 MiB after five generations. During the import trials, the indexed variant wrote 4.9 MiB more median WAL than heap-first alone. The successful expiry removed only the eligible generation, remained idempotent on repeat, and left both the active and rollback-target fingerprints intact.

Keep the reverse index in the disposable candidate. Its maintenance benefit warrants a full-size rehearsal with the same retention and RPC load. The five-way runs include one indexed import p95 above 300 ms. [Historical throughput checkpoints](../../project_context/EVIDENCE.md#exact-historical-records)

## Cross-database COPY relay

The updated worker relays text COPY blocks and merges disjoint ranges of up to 20,000 source IDs on the existing destination session. In the checkpoint 0 sample it sent 10,961,504 bytes across five ranges. The original worker used 36 batches of up to 2,000 Python-decoded rows. The two five-way warmup runs measured 1.97 s median destination-loading time for the original worker and 1.38 s for the updated worker. This package-level comparison includes COPY format, range width and lazy scratch projection.

The paired integration tests exercised an empty range, source COPY failure, a successful retry, a merge uniqueness failure after staging, a committed batch followed by failure, expiry of that failed attempt, and replay of a published snapshot after archive removal. The public generation and the five fingerprints provided the correctness checks.

## Paired worker rehearsal

The old and updated workers used identical unpartitioned destination schemas and all five catalog fingerprints matched. Both runs used 20 local RPC clients and eight-second steady windows. The settled run also gave each target a fixed ten-second idle period before each steady window.

| Run and worker | Median import (range) | Entities per second at median | Steady RPC p95 range | Import RPC p95 range |
|---|---:|---:|---:|---:|
| Focused, original | 12.41 s (10.00–26.33) | 5,541 | 13.1–324.1 ms | 17.7–500.3 ms |
| Focused, updated | 12.15 s (10.42–22.38) | 5,658 | 20.4–390.3 ms | 23.4–416.2 ms |
| Settled, original | 13.01 s (11.66–27.32) | 5,285 | 13.2–457.3 ms | 22.8–432.6 ms |
| Settled, updated | 11.91 s (10.38–22.82) | 5,772 | 16.8–372.9 ms | 23.7–397.9 ms |

The settled comparison showed **1.09× median end-to-end throughput** and a **21% shorter median destination-loading phase** (2.730 s to 2.149 s). The import-time ranges overlapped. Both workers crossed 300 ms in steady and import windows, with no failed requests. The local work verifies output parity and stage-level gains. Hosted full-size throughput, latency, peak disk, and running cost remain open.

The focused and settled results are in `.local/relational-throughput/control/run-0e20bc8b` and `.local/relational-throughput/control/run-9a5673a0`. Reproduce with the relational benchmark, `--variants control core --control-image IMAGE --steady-seconds 8`, and add `--settle-seconds 10` for the settled run. For a deployment decision, the independent hosted destination still needs the staging rehearsal in the rollout guide. [Staging runbook](../../docs/runbooks/relational-catalog-refresh.md)
