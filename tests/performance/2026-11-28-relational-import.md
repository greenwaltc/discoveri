# Core relational import comparison

The relational worker published a 68,749-entity sample in **11.37 s** median. A variant with generation partitions and GIN indexes built after loading took **9.48 s** median. Both variants matched the sorted fingerprints for entities, ordered artist credits, search documents, keys and short-prefix winners.

## Workload and results

The sample used the first 3,500 releases and 16,000 standalone recordings in the cached MusicBrainz JSON snapshot `20261128-001001`. Artist and release-group facts came from that metadata. The derived core archive represents those facts in PostgreSQL text COPY format. Each run published **54,846 songs**, **2,562 albums/EPs**, and **11,341 artists**.

The workers ran on Apple Silicon Colima with four CPUs and 7.7 GiB VM memory. Each worker container had a 3 GiB memory limit. All destinations used Supabase PostgreSQL 17.12. Two warmups established an active and retained generation. Three measured builds per variant read verified local inputs and alternated order. Older generations accumulated equally across variants, so the tests began with one, two, and three retained generations. Twenty local clients made ordinary RPC requests during each measured import, with a 35 ms delay between requests. The p95 values exclude that delay. The steady window was approximately three seconds per trial.

| Variant | Median import, range | Median search preparation | Median WAL per import | Steady p95 range | Import p95 range |
|---|---:|---:|---:|---:|---:|
| Core, standard indexes | 11.37 s, 9.95–16.19 s | 4.66 s | 252.0 MiB | 98.4–340.7 ms | 62.1–283.5 ms |
| Core, private index builds | 9.48 s, 7.81–20.59 s | 4.86 s | 123.4 MiB | 9.5–202.3 ms | 10.9–245.0 ms |

All RPC requests succeeded. Private builds spent **0.28–1.08 s** in the combined analysis and attachment step. After the fifth publication, database sizes were 426.1 MiB and 439.8 MiB respectively. The core scratch database contained 25.2 MiB after loading and indexing the source. The derived core archive was **3.80 MB**. This comparison measures cache reads, projection, database loads, indexing, and publication. Peak disk, CPU, memory consumption and cold network download costs need separate measurement.

In an earlier attempt, the shared expiry statement stalled at the artist-credit foreign-key check during entity deletion. The final trials kept equivalent retained catalogs and excluded expiry. Partition expiry passed the small integration fixture. Full-size expiry remains part of the staging rehearsal.

Keep the standard relational workflow for local use. The partition experiment showed lower WAL and passed the local latency ceiling in these trials. Trial-to-trial latency varied considerably, and two standard relational steady trials exceeded 300 ms. Compare both strategies on full-sized staging with the same query workload and include peak disk, rollback, expiry, and total cloud cost before choosing a production publisher.

## Reproduce locally

Set `MUSICBRAINZ_METADATA_DIR` to a dated directory containing the public `release.tar.xz` and `recording.tar.xz` metadata archives. For a smoke run with the checked-in fixture instead, use `python tests/fixtures/musicbrainz-relational/pack.py .local/relational-sample` and skip the sample builder. Use a fresh workspace path. The runner creates disposable destinations and writes its per-phase logs, fingerprints and measurements under the sample directory.

```sh
mise exec -- python tests/performance/relational_import_sample.py \
  "$MUSICBRAINZ_METADATA_DIR" .local/relational-sample

mise exec -- uv run --locked --project services/catalog-relational-worker \
  python tests/performance/relational_import_benchmark.py .local/relational-sample
```
