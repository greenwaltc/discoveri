# Flutter and Dart client

The web, iOS and Android builds share one search interaction in `apps/client/`. Keep platform launch and configuration code at the edges.

## Code and data boundaries

- Use Effective Dart naming, including `UpperCamelCase` types, `lowerCamelCase` members and `lowercase_with_underscores.dart` files. Use null safety and immutable result models. Keep `dynamic` confined to decoding. Run `dart format`, `flutter analyze` and `flutter test` with the pinned SDK. [Effective Dart style](https://dart.dev/effective-dart/style)
- Widgets render state and dispatch edits, retry and selection. A controller or view model owns input timing and state transitions. Inject a `SearchRepository` with an operation equivalent to `Future<List<SearchHit>> search(String query)`. Keep the Supabase implementation in `lib/data/`. Bind it at startup. [Flutter architecture recommendations](https://docs.flutter.dev/app-architecture/recommendations)
- Give session selection its own state owner and operations. Keep it independent of the query, search results and navigation so clearing one view leaves the selection intact. Expose ordered, read-only snapshots and compare entries by stable entity identity. Let the search list and review sheet compose the same result tile with their own actions.
- Keep thumbnail requests independent of search. Use the same URL for a song and album pointing to the same release group. Verify unavailable artwork preserves row dimensions, accessible labels and the entity link.
- The adapter calls `search_catalog_v1` over HTTPS, maps JSON once and preserves the server's order. Treat a missing results array, unknown entity types and invalid required fields as contract failures. Accept additional object fields so compatible server additions work with installed clients. Load only the environment's public URL and publishable key. [Supabase Dart RPC](https://supabase.com/docs/reference/dart/rpc)

## Input and rendering

1. Every edit invalidates the outstanding request and cancels the pending timer. Use the RPC's Unicode whitespace and scalar count rules to trim input and immediately clear results below two characters. After 200 ms of quiet, dispatch the current edit. Track edit identity independently of query text because a listener can type the same text twice. [Search contract](../../contracts/search/README.md#request)
2. Apply a response or error only while its edit is current and the controller is alive. Dispose timers and subscriptions with the screen. Retry the current query and guard the retry completion the same way.
3. Distinguish idle, loading, successful empty, populated and retryable error states. Render one list with the entity type in each row’s subtitle. Preserve accents, distinguish EPs and show the artist credit for songs, albums and EPs. Let long or non-Latin text wrap or expand accessibly.
4. Construct a URI from the fixed HTTPS origin `musicbrainz.org`, a known group and a validated UUID-format MBID. Map songs to `/recording/{mbid}`, albums and EPs to `/release-group/{mbid}`, and artists to `/artist/{mbid}`. Handle launch failure visibly and keep the current results available.
5. Give selection its own touch and keyboard control alongside the row link. Include the result name and type in add and remove labels. Show the selected state and count in both views. In the review sheet, offer **Remove all** while it has items. Reuse the result tile and keep full titles in accessibility labels when display text wraps or truncates.

## Interaction design and evidence

Start with a compact phone viewport. Keep the primary control reachable with the keyboard visible and increased text size. Adapt margins and content width as space increases while keeping the same control order. Verify the phone layout before evaluating the wider version. [Mobile-up design decision](../../project_context/decisions/0011-mobile-up-client.md)

Keep the same field and focus node through the intro transition. When the clear button or keyboard deletion empties the query, dismiss the keyboard, reset the scroll position and restore the intro and field position. Respect reduced-motion preferences, remove the collapsed intro from accessibility traversal, and keep the search field pinned while results scroll.

Use a labeled search field, visible keyboard focus, logical traversal and a standard link or actionable control for each hit. Make the result’s name, type and any subtype or credit accessible to assistive technology. Keep focus in the field while responses arrive. Announce meaningful status changes without repeatedly interrupting typing. Respect text scaling, touch target sizes and contrast. Check Flutter's accessibility guidelines and exercise keyboard, screen reader and touch navigation on target platforms. [Flutter accessibility testing](https://docs.flutter.dev/ui/accessibility/accessibility-testing)

Drive widget tests with a fake clock or pumped time and controllable futures. Cover edits inside the debounce, out-of-order success and failure, clear while in flight, retry, disposal and all three link mappings. Exercise adding across queries, matching a newly fetched instance of a selected result, clearing search and removing from both views. Exercise the deployed web page plus iOS and Android builds against shared contract examples. [Client plan](../../project_plan/flutter-client.md)
