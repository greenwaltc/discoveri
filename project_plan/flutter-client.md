# Flutter client

Flutter displays one ordered result list and lets users add, remove, and open MusicBrainz entities. The controller trims input, debounces typing, drops outdated results, and exposes a retry after a repository failure. Keep selection independent of the search request so it survives edits and clears.

Use the `SearchRepository` interface to supply ordered `SearchHit` values. The app injects the bundled mock repository at startup. A future service adapter should own transport, decoding, and errors at this boundary. [Client setup](../apps/client/README.md) · [Client standard](../standards/components/client.md)
