# Flutter and Dart client

The web, iOS and Android builds share one search interaction in `apps/client/`. Keep platform launch and configuration code at the edges.

## Code and data boundaries

- Use Effective Dart naming, including `UpperCamelCase` types, `lowerCamelCase` members and `lowercase_with_underscores.dart` files. Use null safety and immutable result models. Keep `dynamic` confined to decoding. Run `dart format`, `flutter analyze` and `flutter test` with the pinned SDK. [Effective Dart style](https://dart.dev/effective-dart/style)
- Widgets render state and dispatch edits, submit, retry and selection. A controller or view model owns input validation and state transitions. Inject a `SearchRepository` with an operation equivalent to `Future<List<SearchHit>> search(String query)`. Bind the search proxy, normalized provider adapter and ranker at startup. [Flutter architecture recommendations](https://docs.flutter.dev/app-architecture/recommendations)
- Give session selection its own state owner and operations. Keep it independent of the query, search results and navigation so clearing one view leaves the selection intact. Expose ordered, read-only snapshots and compare entries by stable entity identity. Let the search list and review sheet compose the same result tile with their own actions.
- Keep thumbnail requests independent of search. Use the provider’s available thumbnails and preserve artwork aspect ratio. Verify unavailable artwork preserves row dimensions, accessible labels and the entity link.

## Input and rendering

1. Trim Unicode whitespace and count scalars. Every edit immediately clears results and invalidates pending work. Allow search for 2–128 scalars. Submit only from the field’s Search button or keyboard Search action.
2. Apply a response or error only while its submission is current and the controller is alive. Suppress duplicate submissions during the same in-flight request. Retry current failures when the provider error allows it.
3. Distinguish idle, loading, successful empty, populated and failure states. Render one ranked list and show the kind and optional subtype and credit. Preserve accents and make long or non-Latin text accessible.
4. Each result and selection row opens the normalized provider entity link. Handle launch failure visibly and retain the current results. Attribute provider content in both views.
5. Give selection its own touch and keyboard control alongside the row link. Include the result name and type in add and remove labels. Show the selected state and count in both views. In the review sheet, offer **Remove all** while it has items. Reuse the result tile and keep full titles in accessibility labels when display text wraps or truncates.

## Interaction design and evidence

Start with a compact phone viewport. Keep the primary control reachable with the keyboard visible and increased text size. Adapt margins and content width as space increases while keeping the same control order. Verify the phone layout before evaluating the wider version. [Mobile-up design decision](../../project_context/decisions/0005-mobile-up-client.md)

Keep the same field and focus node through the intro transition. When the clear button or keyboard deletion empties the query, dismiss the keyboard, reset the scroll position and restore the intro and field position. Respect reduced-motion preferences, remove the collapsed intro from accessibility traversal, and keep the search field pinned while results scroll.

Use a labeled search field, visible keyboard focus, logical traversal and a standard link or actionable control for each hit. Make the result’s name, type and any subtype or credit accessible to assistive technology. Keep focus in the field while responses arrive. Announce meaningful status changes without repeatedly interrupting typing. Respect text scaling, touch target sizes and contrast. Check Flutter's accessibility guidelines and exercise keyboard, screen reader and touch navigation on target platforms. [Flutter accessibility testing](https://docs.flutter.dev/ui/accessibility/accessibility-testing)

Drive widget tests with a fake clock or pumped time and controllable futures. Cover edits without submission, button and keyboard submission, out-of-order completions, clear while in flight, retry, disposal and all three link mappings. Exercise adding across queries, matching a newly fetched instance of a selected result, clearing search and removing from both views. Exercise live search in the normal Chrome, Android and iOS entry points when performing interactive checks. [Client plan](../../project_plan/flutter-client.md)
