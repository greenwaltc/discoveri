# Spotify search in Flutter

Historical plan. MusicBrainz superseded direct Spotify search. See the [canonical search decision](../project_context/decisions/0020-canonical-musicbrainz-search.md) for current behavior.

The Spotify work configured direct requests, normalized provider responses, ported PostgreSQL text ordering to Dart, retained explicit submission and exercised the normal Flutter entry points. See the [Spotify decision](../project_context/decisions/0017-spotify-catalog-search.md) for rationale and the original plan for assumptions, ranking rules and verification.

```sh
git show d125914f4510dc49649c8a67d1d3d2a1ec99783f:project_plan/spotify-search-implementation.md
```
