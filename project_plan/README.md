# Discoveri project plan

Discoveri gives listeners one search box for artists, albums, EPs, and recordings. Flutter shows one result list and keeps a selection across searches. The application currently queries Spotify on explicit submission and ranks a combined list through its search repository.

| Area | Plan |
|---|---|
| Search retrieval and relevance | [Current search](search.md) · [MusicBrainz canonical search implementation guide](musicbrainz-canonical-search.md) · [Elasticsearch roadmap](elasticsearch-roadmap.md) |
| Artist, album and song results | [Flutter client](flutter-client.md) |
| Selection inference preview | [Inference contract](../contracts/selection-inference/README.md) · [Local setup](../supabase/README.md#preview-selection-inference) |
| Recommendation prompt design | [Working notes](recommendation-prompt.md) |
| Preserved MusicBrainz data and subset selection | [Catalog](catalog.md) |
| Launching and checking the app | [Local development](local-development.md) |
| Relevance, UI, and database verification | [Acceptance](acceptance.md) |
| Infrastructure and delivery | [Cloud infrastructure](cloud-infrastructure.md) · [Delivery](delivery.md) |

See the [current handoff](../project_context/STATUS.md) for the state of the local database and the app.
