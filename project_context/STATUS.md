# Current handoff

**December 2, 2026**

| Area | State |
|---|---|
| Catalog | Local `discoveri` retains snapshot `20261128-002205` as active generation **10**. Its migration ledger records only `20261201000000`. Generation 10 contains 47,189,562 entities. Relation identities, storage, effective table grants, and sampled MusicBrainz records matched before and after the rebase. [Database guide](../supabase/README.md) |
| Flutter | The app injects a bundled mock through `SearchRepository`. All 11 Flutter widget tests and the JavaScript web release build passed. [Client guide](../apps/client/README.md) |
| Search | The reference fixture contains 14 artists, including an artist-only P!nk alias case, plus 68 core releases and 767 recordings. There are 1,008 queued queries, including 131 first-pass cases. Spotify and Apple Music observations and relevance judgments are pending. [Search fixture](../project_plan/search-surface.json) · [Elasticsearch roadmap](../project_plan/elasticsearch-roadmap.md) |

[Baseline decision](decisions/0015-elasticsearch-development-baseline.md) · [Historical evidence](EVIDENCE.md)
