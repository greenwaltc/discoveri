# Flutter client

**Owns** the search screen, input timing, result presentation and opening an entity page on web, iOS and Android. Keep these in `apps/client/`, with the Supabase adapter under `lib/data/`. The web build also supplies a Docker image that serves static files.

Design from the phone viewport up. Put the labeled search field in the initial view, account for safe areas and the on-screen keyboard, and constrain the same content column on larger screens. The first UI milestone is query entry and clearing. The steps below describe the connected search experience. [Mobile-up design decision](../project_context/decisions/0011-mobile-up-client.md)

## Search interaction

1. Trim input. Below two characters, clear the results. On **every** edit, invalidate the previous request, including when the field is cleared.
2. After 200 ms without an edit, ask `SearchRepository` for results. Only the latest edit can update the screen. Ignore late errors as well as late successes.
3. Show loading, results, empty and retryable error states. Preserve the three labeled result groups and the ordering supplied by the server. Include artist credits where they distinguish identically titled works.
4. On selection, build an HTTPS MusicBrainz link from the result group and validated MBID (MusicBrainz identifier). Use the paths `/recording/{mbid}`, `/release-group/{mbid}` and `/artist/{mbid}`. Both albums and EPs use the release-group path.

## Development boundary

The UI calls a Dart interface equivalent to `Future<SearchGroups> search(String query)`. Its Supabase implementation calls the [search RPC](search.md) using the publishable key and ordinary HTTPS. Flutter needs only the public project configuration at runtime. Keep the repository injectable so widget tests can supply responses in any order.

**Ready when** a keyboard or touch user can enter a query, distinguish an EP from an album and open the correct entity. Simulate a slow first response followed by a fast second one, clearing the field in flight, an empty response and a failed request. Run the same interaction on a browser and in iOS and Android builds. The initial release ends at the MusicBrainz page.

Reference: [Supabase Flutter RPC](https://supabase.com/docs/reference/dart/rpc).
