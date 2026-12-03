# 0013. Accumulate search selections in the Flutter session

**Accepted · 2026-11-29**

Use a separate add or remove control per result and a review sheet accessible from the pinned search header. A row tap still opens the entity link established in [Flutter and search scope](0001-flutter-and-search-scope.md).

Keep one in-memory selection per search session. Search edits and clears leave it intact. Use entity type and MBID to identify an entry across responses, and preserve insertion order in the review sheet. Provide individual removal and a single action to empty the sheet. Keeping selection local allows anonymous use.

[Flutter plan](../../project_plan/flutter-client.md) · [Client standards](../../standards/components/client.md)

The Spotify prototype keys selection by source, kind and provider ID. [Successor decision](0017-spotify-catalog-search.md)
