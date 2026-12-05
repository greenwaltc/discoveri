# Flutter client

One ranked Flutter list. Open MusicBrainz links and add or remove session selections. Editing trims and validates the draft, clears previous results and invalidates pending replies. The search field’s button and keyboard Search action submit the current draft. A new request displays a loading state and a retry appears on recoverable errors. Keep selection independent of the search request so it survives edits and clears.

The entry point injects the Supabase `SearchRepository`. Widgets consume immutable hits in server order with source, type, ID, title, optional credit and artwork, and an entity link. [Client setup](../apps/client/README.md) · [Client standard](../standards/components/client.md)

Configured debug builds support selection inference in the review sheet. An explicit submission sends the selection’s available musical facts and an optional musical direction through the local Supabase function. The dialog displays ranked recommendations with match labels and listening cues. [Inference contract](../contracts/selection-inference/README.md) · [Local preview](../supabase/README.md#preview-selection-inference)
