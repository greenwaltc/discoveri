# Acceptance

Run `task dev:check` against synthetic responses. Verify explicit submission, clearing, empty results, stale responses, retry, mixed ordering, selection and typed MusicBrainz links. For live verification, submit a query from Chrome and through the normal Android and iOS launchers with the public local Supabase settings.

Verify database changes on a fresh database and a disposable populated database. Compare constraints, indexes, grants, and sampled records for the active generation before and after an upgrade. Verify that anonymous and authenticated client roles lack access to private catalog data.

Follow the [canonical search qualification protocol](musicbrainz-canonical-search.md#qualification-thresholds) for relevance, HTTP latency, and time to visible results. Evaluate on the representative subset before repeating the checks on the complete catalog.
