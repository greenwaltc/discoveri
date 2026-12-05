# Discoveri

Search MusicBrainz artists, albums and songs. **+** adds across queries. **Selected** reviews or removes items.

## Local development

| Task | When to use it |
|---|---|
| `task dev:cold-start` | Install pinned tools and Flutter dependencies, set up local Supabase settings on first launch, and launch the app. |
| `task dev:warm-start` | Launch the app in Chrome. Pass `PLATFORM` and `DEVICE` to use a mobile target. |
| `task dev:check` | Check the launchers, Dart formatting, Flutter analysis, and tests. |
| `task dev:cleanup` | Clear generated Flutter build files. |
| `task client:build:web` | Build a Flutter web release for local use. |

Use `task dev:shutdown` to stop services and retain data. [Flutter settings and devices](apps/client/README.md)

[Debug inference](supabase/README.md#preview-selection-inference) · [Catalog and migrations](supabase/README.md) · [Elasticsearch roadmap](project_plan/elasticsearch-roadmap.md)

[Project map](project_plan/README.md) · [Handoff](project_context/STATUS.md) · [Standards](standards/README.md)
