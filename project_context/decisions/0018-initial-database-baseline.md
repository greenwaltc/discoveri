# 0018. Adopt one initial catalog migration and ranked search contract

**Accepted · November 27, 2026**

Discoveri starts from one initial migration in an empty Supabase database. The migration defines the final catalog, snapshot procedures, search indexes and service roles directly. Local seed data lives in `supabase/seed.sql`.

`public.search_catalog_v1` is the sole public search function. Its ranked request and response implement the ordering and candidate selection in [0016](0016-globally-ranked-search.md) and [0017](0017-search-candidate-work.md). The existing initial development history is replaced by a fresh-database baseline. Use a fresh project for rollout and reset an existing local stack only when its data can be discarded.

[Initial migration](../../supabase/migrations/20261127000400_initial_catalog.sql) · [Search contract](../../contracts/search/README.md) · [Local setup](../../supabase/README.md)
