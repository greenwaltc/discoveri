# Discoveri

Search the MusicBrainz catalog for artists, albums and songs and build a selection across queries. Use the plus beside a result to add it, and open **Selected** to review or remove items.

## Local development

| Task | When to use it |
|---|---|
| `task dev:cold-start` | Install pinned tools and Flutter dependencies, set up local Supabase settings on first launch, and launch the app. |
| `task dev:warm-start` | Launch the app in Chrome. Pass `PLATFORM` and `DEVICE` to use a mobile target. |
| `task dev:check` | Check the launchers, Dart formatting, Flutter analysis, and tests. |
| `task dev:cleanup` | Clear generated Flutter build files. |
| `task client:build:web` | Build a Flutter web release for local use. |

Flutter uses exported Supabase settings first and falls back to `.local/supabase-flutter.json`. Cold start creates the file when local settings are needed. Use `task dev:shutdown` to stop the local services and keep their data. [Client setup and device instructions](apps/client/README.md)

Configured debug builds can also analyze selected items through the local Edge Function. [Inference setup](supabase/README.md#preview-selection-inference)

The populated local Supabase project is the MusicBrainz source for the representative development subset. Catalog access and migration instructions are in the [database guide](supabase/README.md). The [Elasticsearch roadmap](project_plan/elasticsearch-roadmap.md) preserves the path to ranked catalog retrieval. Use the [project map](project_plan/README.md), [handoff](project_context/STATUS.md), and [development standards](standards/README.md) for related work.
