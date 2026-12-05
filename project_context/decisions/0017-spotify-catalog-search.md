# 0017. Use Spotify for the Flutter search prototype

**Superseded · 2026-12-04** by [0020](0020-canonical-musicbrainz-search.md).

Submitted artist, album and track queries use Spotify Web API Search. The Flutter app opens the provider’s entity links and identifies session selections by source, kind and opaque ID. Bind the provider and mixed-list text ranker behind the existing repository so changes to either stay outside the screen.

Submit from the field’s button or keyboard action. Fetch one page for the US market and rank those candidates together before returning 15. The ranker uses the PostgreSQL prototype’s text ordering as a starting point. Spotify supplies candidate recall and per-type ordering.

For this local prototype, compile development app credentials from an ignored file and exchange them directly from Flutter, without listener sign-in. A distributed build exposes those credentials to its recipients. The future migration moves credential exchange to a service and rotates any credentials used in shipped artifacts. Keep the preserved MusicBrainz catalog and Elasticsearch implementation path available for later work.

[Implementation guide](../../project_plan/spotify-search-implementation.md) · [Historical credential migration](https://github.com/greenwaltc/discoveri/blob/263bcec/project_plan/spotify-credential-migration.md) · [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md)

This decision updates the link destination in [0001](0001-flutter-and-search-scope.md), selection identity in [0013](0013-session-selection.md), and the active app’s mock binding from [0015](0015-elasticsearch-development-baseline.md).
