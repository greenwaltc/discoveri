# 0001. Use Flutter for a public music search

**Accepted · 2026-11-18**

Use one Flutter client for anonymous web, iOS and Android search. Songs are recordings. Albums and EPs are release groups. Artists are a third result type. Each hit opens its MusicBrainz page.

Keep UI logic behind Dart’s `SearchRepository` so tests can use a fake and the backend can evolve independently. Reserve Supabase Auth for future accounts.

[Project overview](../../project_plan/README.md) · [Flutter plan](../../project_plan/flutter-client.md) · [Mobile-up design](0005-mobile-up-client.md)

[Session selection](0013-session-selection.md) extends result interaction with a separate selection control.

The Spotify prototype uses provider entity links. [Successor decision](0017-spotify-catalog-search.md)
