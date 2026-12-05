# Discoveri

Search the MusicBrainz catalog for artists, albums and songs and build a selection across queries. Use the plus beside a result to add it, and open **Selected** to review or remove items.

## Local development

| Task | When to use it |
|---|---|
| `task dev:cold-start` | Install pinned tools, resolve Flutter dependencies, and launch the app. |
| `task dev:warm-start` | Launch the app in Chrome. Pass `PLATFORM` and `DEVICE` to use a mobile target. |
| `task dev:check` | Check the launchers, Dart formatting, Flutter analysis, and tests. |
| `task dev:cleanup` | Clear generated Flutter build files. |
| `task client:build:web` | Build a Flutter web release for local use. |

Start local Supabase and configure its public client settings before trying a search. [Client setup and device instructions](apps/client/README.md).

Configured debug builds can also analyze selected items through the local Edge Function. [Inference setup](supabase/README.md#preview-selection-inference)

The populated local Supabase project is the MusicBrainz source for the representative development subset. Catalog access and migration instructions are in the [database guide](supabase/README.md). The [Elasticsearch roadmap](project_plan/elasticsearch-roadmap.md) preserves the path to ranked catalog retrieval. Use the [project map](project_plan/README.md), [handoff](project_context/STATUS.md), and [development standards](standards/README.md) for related work.
