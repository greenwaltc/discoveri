# Observability and recovery

Measure search health through request latency, errors, and representative known results once the service is available. Track index build duration, storage, and refresh outcomes separately from query metrics.

Use the project event schema to investigate individual failures. For service alerts, measure sustained user-visible errors and latency. [Structured logging](logging.md) · [Google SRE monitoring guidance](https://sre.google/sre-book/monitoring-distributed-systems/)

Rehearse recovery by restoring a known-good index and ranking configuration and verifying representative searches. Verify database recovery on disposable storage and confirm access, constraints, and the active generation. [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md) · [Database baseline](../../supabase/README.md)
