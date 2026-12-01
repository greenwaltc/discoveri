# 0018. Adopt one initial catalog migration and ranked search contract

[Superseded by the Elasticsearch development baseline](0040-elasticsearch-development-baseline.md).

**Accepted · 2026-11-27**

The fresh Supabase baseline creates the catalog, ingestion functions, indexes and roles in one initial migration. Local seed data lives in `supabase/seed.sql`. The sole public endpoint is `public.search_catalog_v1` with ranked results and tiered candidate selection.

Roll out the baseline on a fresh project. Reset a pre-baseline local stack only when its data can be discarded.

[ADR 0035](0035-search-ranking-signals.md) adds a planned v2 endpoint by forward migration alongside this baseline's v1.

[0016](0016-globally-ranked-search.md) · [0017](0017-search-candidate-work.md) · Initial migration (`supabase/migrations/20261127000400_initial_catalog.sql` at `23cbd88`) · Search contract (`contracts/search/README.md` at `23cbd88`) · [Local setup](../../supabase/README.md)
