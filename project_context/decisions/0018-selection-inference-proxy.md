# 0018. Proxy selection inference through Supabase

**Accepted · 2026-12-02**

Restore the inference preview from `dev-open-api-scaffold` in configured Flutter debug builds. The listener submits a selection snapshot from the review sheet through `SelectionInferenceService`. The Edge Function sends exactly one bounded request per submission to the OpenAI Responses API. Load the OpenAI key, model and reasoning effort at the function entry point through runtime environment settings. Reasoning effort defaults to `none`. The local CLI supplies an ignored environment file. Production can inject the same settings through its secret store. Keep this preview local. Revisit caller access and shared usage limits before public rollout.

Send the selected entity type, name, known writing credits and release year to the model. Older requests can omit the type. Model performing artist credits separately from authorship. Use null for unknown authorship or year. The prototype uses an injectable inference API and a separate pass-through deserializer for model text until the response format is decided.

The [ranked recommendation contract](0019-ranked-recommendation-preview.md) supersedes the pass-through response and extends the selected facts.

[Session selection](0013-session-selection.md) · [Spotify prototype decision](0017-spotify-catalog-search.md) · [Inference contract](../../contracts/selection-inference/README.md) · [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)
