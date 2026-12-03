# Current handoff

**December 2, 2026**

| Area | State |
|---|---|
| Catalog | Local `discoveri` retains snapshot `20261128-002205` as active generation **10**. Its migration ledger records only `20261201000000`. Generation 10 contains 47,189,562 entities. Relation identities, storage, effective table grants, and sampled MusicBrainz records matched before and after the rebase. [Database guide](../supabase/README.md) |
| Flutter | Spotify is the default provider. The app submits explicitly and ranks artists, albums and songs in one list. A live Dart adapter query returned 15 mixed results. All 7 launcher checks, 25 Flutter tests and the web, Android APK and unsigned iOS release builds passed. Interactive Chrome, Android and iOS checks are deferred. [Client setup](../apps/client/README.md) · [Implementation checkpoints](../project_plan/spotify-search-implementation.md) |
| Search | Spotify serves the Flutter prototype. The Elasticsearch roadmap preserves the alternative retrieval path. The reference fixture contains 14 artists, 68 core releases, 767 recordings, and 1,008 queries. The collector has saved 701 Spotify Web API responses and can resume the remaining queries. Spotify and Apple Music UI observations and relevance judgments are pending. [Search fixture](../scripts/data/search-surface.json) · [Collection guide](../project_plan/search.md#collect-spotify-web-api-results) |
| Selection inference | A configured debug build can submit a selection through the local Supabase Edge Function. The prompt carries entity types, names, known writing credits and release years. Seven handler tests with simulated provider responses passed. An entry-point check verified default, configured and invalid OpenAI reasoning effort with mock HTTP. All 7 launcher checks and 26 Flutter tests passed. The local gateway passed preflight. The Edge Function returned a sanitized 503 with empty OpenAI settings and a sanitized 400 for an empty selection with the development configuration loaded. Live OpenAI verification is pending. [Local preview](../supabase/README.md#preview-selection-inference) · [Inference contract](../contracts/selection-inference/README.md) |

[Spotify prototype decision](decisions/0017-spotify-catalog-search.md) · [Baseline decision](decisions/0015-elasticsearch-development-baseline.md) · [Historical evidence](EVIDENCE.md)
