# Discoveri

Search a small set of bundled music examples and build a selection across queries. Use the plus beside a result to add it, and open **Selected** to review or remove items.

## Local development

| Task | When to use it |
|---|---|
| `task dev:cold-start` | Install pinned tools, resolve Flutter dependencies, and launch the mock-backed app. |
| `task dev:warm-start` | Launch the app in Chrome. Pass `PLATFORM` and `DEVICE` to use a mobile target. |
| `task dev:check` | Check the launchers, Dart formatting, Flutter analysis, and tests. |
| `task dev:cleanup` | Clear generated Flutter build files. |
| `task client:build:web` | Build a Flutter web release with bundled results. |

Try `Depeche Mode`, `Violator Dep`, or `Radiohead` in the mock app. Flutter setup and device instructions are in the [client guide](apps/client/README.md).

The populated local Supabase project is the MusicBrainz source for the representative development subset. Catalog access and migration instructions are in the [database guide](supabase/README.md). The [Elasticsearch roadmap](project_plan/elasticsearch-roadmap.md) describes how ranked search will be built and evaluated. Use the [project map](project_plan/README.md), [handoff](project_context/STATUS.md), and [development standards](standards/README.md) for related work.
