# Observability and recovery

Measure search health through request latency, errors, and representative known results once the service is available. Track index build duration, storage, and refresh outcomes separately from query metrics.

Use structured events with UTC timestamps, unit-bearing fields, and bounded labels. Exclude raw listener queries, tokens, connection strings, and signing material. [Google SRE monitoring guidance](https://sre.google/sre-book/monitoring-distributed-systems/)

Rehearse recovery by restoring a known-good index and ranking configuration and verifying representative searches. Verify database recovery on disposable storage and confirm access, constraints, and the active generation. [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md) · [Database baseline](../../supabase/README.md)
