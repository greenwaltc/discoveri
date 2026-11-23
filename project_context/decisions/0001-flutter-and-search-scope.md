# 0001. Use Flutter for a public music search

**Status** · Accepted  
**Recorded** · 2026-11-18

The first release centers on finding music quickly. Share the search experience across web, iOS, and Android in one Flutter client. Anyone can search. Present Songs, Albums including EPs, and Artists. Selecting a result opens its MusicBrainz entity page. Songs correspond to recordings, and albums and EPs correspond to release groups.

Keep the UI behind a Dart `SearchRepository` interface so a fake can drive interaction tests and the backend can change without redesigning the screen. Supabase Auth is reserved for future account features.

[Project overview](../../project_plan/README.md) · [Flutter plan](../../project_plan/flutter-client.md) · [Mobile-up design](0011-mobile-up-client.md)
