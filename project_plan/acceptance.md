# Acceptance

Run `task dev:check` against synthetic responses. Verify explicit submission, clearing, empty results, stale responses, retry, mixed ordering, selection and Spotify links. For live verification, submit a query from Chrome and through the normal Android and iOS launchers with local credentials.

Verify database changes on a fresh database and a disposable populated database. Compare constraints, indexes, grants, and sampled records for the active generation before and after an upgrade. Verify that anonymous and authenticated client roles lack access to private catalog data.

Follow the [Elasticsearch roadmap](elasticsearch-roadmap.md) for relevance and time-to-visible-results targets. Develop and evaluate on the representative subset before repeating the checks on the complete index.
