# Flutter client

**Owns** the search screen, input timing, result presentation, selection and entity links on web, iOS and Android. Keep these in `apps/client/`, with the Supabase adapter under `lib/data/`. The web build also supplies a Docker image that serves static files.

Design from the phone viewport up. Put the labeled search field in the initial view, account for safe areas and the on-screen keyboard, and constrain the same content column on larger screens. On focus, fade and collapse the intro so the field moves into a pinned header. Keep the compact layout while a query remains, so dismissing the keyboard keeps the results in view. When the query is cleared, dismiss the keyboard, reset the scroll position, and animate the intro and field back to the starting layout. [Mobile-up design decision](../project_context/decisions/0011-mobile-up-client.md) · [Search layout decision](../project_context/decisions/0013-search-clear-and-row-labels.md)

## Search interaction

1. Trim input. Below two characters, clear the results. On **every** edit, invalidate the previous request, including when the field is cleared.
2. After 200 ms without an edit, ask `SearchRepository` for results. Only the latest edit can update the screen. Ignore late errors as well as late successes.
3. Show loading, results, empty and retryable error states. Show up to 15 results in one scrollable list, preserving the global order received from the search RPC. Put Song, Album, EP, or Artist in each row’s subtitle, alongside the artist credit or artist subtype when available.
4. Tap the row to open an HTTPS MusicBrainz link built from the result type and validated MBID (MusicBrainz identifier). Use the paths `/recording/{mbid}`, `/release-group/{mbid}` and `/artist/{mbid}`. Both albums and EPs use the release-group path.
5. Use the row’s plus or checkmark to add or remove it. The **Selected** count opens a sheet that lists the current selection in insertion order. Remove one item or use **Remove all** to empty the sheet. Keep selections across query changes and clears for the current session. Identify entries by type and MBID. [Selection decision](../project_context/decisions/0032-session-selection.md)

In both views, render entity titles on at most two lines and show an ellipsis when they overflow. Keep the full title available to assistive technology.

## Development boundary

The planned v2 release preserves a canonical recording title's visible live/remix qualifier when the title needs clipping. The results list and selection sheet share this behavior. Switch the Supabase adapter after its target serves validated v2 results. [Release context and client cutover](ranking/03-release-context.md)

The UI calls a Dart interface equivalent to `Future<List<SearchHit>> search(String query)`. Its Supabase implementation calls the search RPC using the publishable key and ordinary HTTPS. Keep the repository injectable so widget tests can supply responses in any order. [Search RPC](search.md)

Build tasks select a dev, staging or production JSON profile and apply environment variable overrides per setting. Serve the resolved public Supabase pair in `config.json` beside the hosted web app. Native builds embed the pair as Dart defines. Flutter validates the settings at startup. [Environment profiles and build commands](../apps/client/README.md#build-by-environment)

Visible rows fetch covers separately from search. Use the chosen edition’s release group for songs and the result’s own group for albums and EPs. An older song result may supply only an edition. Artwork failures leave the entity icon and link usable. [Artwork decision](../project_context/decisions/0033-release-group-artwork.md)

For physical debug runs, the launcher discovers local Supabase and supplies a reachable URL for the Flutter session. Android uses a device loopback port forwarded over ADB. iPhone uses Caddy over Wi-Fi and the standard iOS certificate trust settings. [Android workflow](../apps/client/guides/android-device.md) · [iPhone workflow](../apps/client/guides/ios-device.md)

## Selection inference preview

The debug selection sheet submits an ordered snapshot through an injected repository without a user session. A Supabase Edge Function sends bounded catalog metadata to OpenAI and returns a short summary. The versioned contract keeps provider credentials and model selection on the server. Authorization and abuse controls are deferred. Weighted matching and catalog-backed results can build on this request path. [Inference contract](../contracts/selection-inference/README.md) · [Hosting decision](../project_context/decisions/0037-selection-inference-proxy.md)

**Ready when** a keyboard or touch user can enter a query, distinguish an EP from an album and open the correct entity. Simulate a slow first response followed by a fast second one, clearing the field in flight, an empty response and a failed request. Add results from two searches, clear the field, then remove an entry from the review sheet and confirm its result row is deselected on the next search. Run the same interaction on a browser and in iOS and Android builds.

Reference: [Supabase Flutter RPC](https://supabase.com/docs/reference/dart/rpc).
