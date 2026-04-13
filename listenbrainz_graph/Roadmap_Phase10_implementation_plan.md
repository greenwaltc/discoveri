# Roadmap Phase 10 — Logging and metrics (implementation plan)

This document splits **Phase 10** from [Roadmap.md](Roadmap.md) into two parts and spells out how to implement **Part A** now. **Part B** is deferred: OpenTelemetry and Prometheus export.

---

## Phase 10 scope split

| Part | Scope |
|------|--------|
| **Part A** (this plan) | Stdlib logging (stderr + rotating/truncated file under `logs/`), centralized configuration, instrumentation on worker/API/reconcile/DB as appropriate, in-process runtime metrics in `app/metrics.py`, `scripts/inspect_metrics.py` with **simple daily rollup** SQL against PostgreSQL (and SQLite where tests apply), `.env.example`, and tests. |
| **Part B** (later) | OpenTelemetry instrumentation, **Prometheus metric export**, and optional **OTLP log export** (or other Prometheus-aligned logging bridges), including exporters, scrape endpoint or push gateway, trace propagation, and semantic conventions. Not started until Part A is stable. |

---

## Part A — objectives

- Align with the roadmap **operations layer** (logging + metrics) and suggested layout: `app/metrics.py`, `scripts/inspect_metrics.py`, `logs/`.
- Make the long-lived crawler **observable** without running a metrics server in Part A.
- Persist **inspection-oriented** KPIs via SQL (including **daily rollups**), matching the spirit of [Roadmap.md](Roadmap.md) “Metrics to track” (artists, edges, queue depth, fetch outcomes, latency signals where possible, etc.).

---

## Logging requirements (Part A)

- **Dual sinks:** every log record must go to **both** (1) **stderr** and (2) a **single file** under `logs/` (e.g. `logs/app.log` or `logs/worker.log`).
- **File behavior on restart:** when the **main thread** starts (e.g. `app/main.py` entrypoint before seed/worker), the log file must be **truncated / recreated** so each process run begins with a clean file for debugging. Stderr is unchanged (append-only in the shell/journal).
- **Configuration:** level and paths come from settings / environment (see Step 6 and `.env.example`).

---

## Step-by-step plan (Part A)

### Step 1 — Clarify scope and defaults

- **Logging:** stdlib `logging` only; **default log format is JSON** (observability-friendly); set `LOG_FORMAT=text` for human-readable lines. Configuration is loaded from **repository-root `.env`** when that file exists (then process environment), with `override=False` so pre-set environment variables still win.
- **Metrics:** (a) **in-process counters** in `app/metrics.py`; (b) **SQL-backed** aggregates and **daily rollups** in `scripts/inspect_metrics.py`.
- **Out of scope for Part A:** OTel, Prometheus scrape endpoints, push gateways, distributed tracing (reserved for **Part B**).

---

### Step 2 — Centralize logging configuration

- Add **`app/logging_config.py`** (or equivalent) that:
  - Applies **`Settings.log_level`** (see [app/config.py](app/config.py)).
  - Attaches **two handlers** to the application logger tree (e.g. namespace `listenbrainz_graph` or `app`):
    - **`StreamHandler(sys.stderr)`**
    - **`FileHandler`** (or `WatchedFileHandler` if needed later) targeting a path under **`logs/`**, opened with mode **`w`** (or explicit truncate on startup) so **each main-process restart clears the file**.
  - Uses a shared format string including timestamp, level, logger name, and **`worker_id`** from settings when relevant.
- Call the setup **once** at process start from **[app/main.py](app/main.py)** before `seed_artist_jobs` and the worker loop; call from any other top-level entrypoints (e.g. one-shot fetch scripts) so behavior is consistent.
- Ensure the **`logs/`** directory exists at startup (create if missing); keep **`logs/.gitkeep`** if the repo ignores `logs/*` except gitkeep.

---

### Step 3 — Instrument the hot path

Add structured, high-signal log lines (avoid secrets and full API bodies):

| Area | What to log |
|------|----------------|
| **Worker** ([app/worker.py](app/worker.py)) | Idle vs claimed job; `job_id`, `artist_mbid`, `job_type`; outcome `completed` / `failed` / `idle`; short reconciliation summary when present. |
| **API client** ([app/api.py](app/api.py)) | Request outcome, HTTP status, retry count, **latency**; warnings/errors for timeouts and HTTP errors. |
| **Reconcile** ([app/reconcile.py](app/reconcile.py)) | Per successful reconcile: source MBID, neighbor count, counts for new/changed/missing/enqueued where available from `ReconciliationResult`. |
| **DB** ([app/db.py](app/db.py)) | Optional: connection failures and unexpected errors at WARNING+. |

---

### Step 4 — Introduce `app/metrics.py` (runtime counters + hooks)

- Maintain **in-process counters** (and optionally simple latency stats), e.g. fetch attempts/successes/failures, jobs completed/failed, reconcile invocations.
- Expose small functions: `record_fetch_latency(...)`, `inc_*`, etc., called from worker/API/reconcile boundaries.
- **Deferred (implement later, not in initial Part A merge):** an optional **periodic INFO log line** summarizing in-process metric counters on a **1-minute** interval (e.g. background timer or “every N idle iterations with wall-clock guard”). **Document this hook** in code (TODO or ticket) so Part A can ship without the timer first; add the 1-minute snapshot when ready.

---

### Step 5 — `scripts/inspect_metrics.py` and simple daily rollup SQL

- Implement **[Roadmap.md](Roadmap.md)** “Metrics to track” **where the schema supports it**, using **read-only** queries via existing [app/db.py](app/db.py) + settings.
- Prefer **simple daily rollup** patterns: `DATE_TRUNC('day', ...)` in PostgreSQL (and compatible patterns or simplified day-buckets for SQLite in tests if you run the script there).
- Examples to include (adjust column names to match [sql/001_init.sql](sql/001_init.sql)):
  - Totals: artists count, active edges count, crawl_queue counts by `status`.
  - **Per day:** successful vs failed fetch runs, new artists/edges if inferable from timestamps, average `neighbor_count` per day.
  - Optional: queue growth snapshot (pending count now vs 24h ago) if you store enough history; otherwise document as “future column/rollup table.”
- Script output: human-readable table and/or `--json` for tooling.

---

### Step 6 — Configuration and `.env.example`

- **Create** [`.env.example`](.env.example) at the repo root (it does not exist yet) documenting at least:
  - Existing vars from [app/config.py](app/config.py) that affect runtime.
  - **New / logging:** e.g. `LOG_LEVEL`, `LOG_FILE` (default under `logs/`), `LOG_FORMAT` (default **`json`** in application code; `.env.example` documents both).
  - Any **metrics script** toggles if added (e.g. database DSN reuse via existing env).
- **Update** `.env.example` whenever new logging or metrics-related env vars are added in Part A.

---

### Step 7 — Verification

- **Manual:** run the worker with `LOG_LEVEL=DEBUG`; confirm duplicate lines on stderr and under `logs/`; restart twice and confirm the **log file is truncated** each time.
- **Automated:** tests using `unittest` `assertLogs` or a temporary log directory; optional test that `inspect_metrics` entrypoint runs against in-memory SQLite with fixture data.

---

### Step 8 — Recommended implementation order (Part A)

1. Logging bootstrap (dual handler, truncate-on-start file) + wire from `app/main.py`.
2. Worker + API client instrumentation.
3. `app/metrics.py` hooks (without the 1-minute snapshot timer until follow-up).
4. `scripts/inspect_metrics.py` + daily rollup SQL.
5. Reconcile / optional DB logs + tests + `.env.example`.
6. Add the **1-minute** optional counter snapshot log (Step 4 deferred item).

---

## Part B — OpenTelemetry, Prometheus, and export (outline only)

- Add OTel SDK + exporter configuration (resource attributes, service name, `worker_id`).
- Traces: spans around HTTP client calls, DB transactions, worker iteration, reconcile.
- Metrics: Prometheus exporter (pull) and/or OTLP metrics (push) — choose one primary path for Ubuntu single-node.
- Logs: optional OTLP log export or a Prometheus-friendly logging pipeline if you want parity with metrics backends.
- Document scrape/journal integration for **Phase 11** (systemd).
- **Depends on Part A:** stable log fields and metric names to avoid churn.

---

## Notes

- Part A deliberately avoids a long-lived metrics HTTP server unless you add a minimal admin port later; **inspection is pull-based** via `inspect_metrics.py` plus logs.
- Truncating the log file on each main start matches **debuggability per run**; use the system journal or external aggregation if you need cross-restart log history on the server.

---

## Part A implementation verification (cross-check)

| Plan item | Status |
|-----------|--------|
| Dual logging (stderr + `logs/` file), truncate on process start | Implemented in `app/logging_config.py`; wired from `app/main.py` and `scripts/fetch_artist_once.py` / `scripts/inspect_metrics.py`. |
| `Settings.log_level`, `LOG_FILE`, default **`LOG_FORMAT=json`** | `app/config.py`; JSON lines use ISO-8601 `ts` (UTC). |
| `.env` when present | `load_dotenv` on **repo-root `.env`** if it exists, else cwd `.env`, else no file (no-op); `override=False`. |
| Instrument worker, API, reconcile, DB connect failures | `app/worker.py`, `app/api.py`, `app/reconcile.py`, `app/db.py`. API logs exhausted retries with attempt count. |
| `app/metrics.py` + hooks; **deferred** 1-minute snapshot | Counters + TODO in `app/metrics.py`. |
| `scripts/inspect_metrics.py` + daily rollups | `app/inspect_metrics.py` + script; optional queue “now vs 24h” **not** implemented (documented in `inspect_metrics` module doc). |
| `.env.example` | Present and aligned with config. |
| Automated tests | `tests/test_logging_config.py`, `tests/test_inspect_metrics.py`, `tests/test_metrics.py`, config tests. |
