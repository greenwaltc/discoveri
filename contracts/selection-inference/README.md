# Selection inference v1

Send JSON to `POST /functions/v1/selection-inference-v1`. Flutter supplies the Supabase publishable key in `apikey`. The local preview accepts requests without a user session and supports browser preflight through `OPTIONS`.

```json
{
  "selection": [
    {"type":"song","name":"Lanterns","artist_credit":"Lantern Ensemble","authorship":"Writer One, Writer Two","year":1999},
    {"type":"album","name":"Lanterns Again","subtype":"EP","artist_credit":"Lantern Ensemble"},
    {"type":"artist","name":"Another Ensemble"}
  ],
  "direction": "Intimate vocals"
}
```

Send 1–20 items and up to 64 KiB of JSON. Each item requires a nonblank `name`. Flutter supplies `type` (`song`, `album` or `artist`). Older callers can omit it. `artist_credit` names performers and `authorship` names known writers or composers. Flutter uses the MusicBrainz search result's resolved title and ordered performer credit. Release year and writing credits are optional catalog facts. The optional `subtype` can distinguish an EP or compilation. Text inputs are limited to 240 Unicode code points each. A supplied year must be an integer from 1 to 9999.

The edge function builds the prompt from these musical facts in selection order. Missing, null or blank optional descriptions and absent or null years are omitted. Omitting `direction`, setting it to null or leaving it blank removes both the field and its ranking instruction. Provider IDs, URLs and artwork stay out of the prompt.

## Ranked response

The cold-start preview asks the model to generate recommendations. The response schema defines an ordered array of up to ten items. Songs and albums have a separate performing `artist`. Each result includes a listening cue and a `strong` or `partial` match label relative to this request. Recommendations are model suggestions, with catalog verification left for a later stage. An empty array is valid when the model cannot identify a useful match. The Edge Function validates the result and generates the v1 `summary` for display.

```json
{
  "recommendations": [
    {"type":"song","name":"Example Song","artist":"Example Artist","match":"partial","reason":"Carries the clipped groove, with a brighter vocal delivery."}
  ],
  "summary":"1. Example Song — Example Artist (song) · Partial match\nCarries the clipped groove, with a brighter vocal delivery."
}
```

Edit the instructions, optional direction clause and OpenAI response schema in the [recommendation templates](../../supabase/functions/selection-inference-v1/templates/recommendations.ts). The function imports this module into its bundle. Wording changes use the same release process as function code. When changing response fields, update the [response reader](../../supabase/functions/selection-inference-v1/recommendation_response.ts), this contract and the [handler tests](../../supabase/functions/selection-inference-v1/handler.test.ts) together. Use a model that supports the [OpenAI structured output format](https://developers.openai.com/api/docs/guides/structured-outputs).

Errors return a JSON `error` code. The gateway can return its own authentication errors. The client retries only on explicit action.

| Status | Meaning |
|---|---|
| 400 or 415 | Invalid selection or unsupported request content type |
| 405 | Unsupported request method |
| 429 | Inference provider rate limit |
| 502 or 504 | Provider failure, invalid output, or timeout |
| 503 | Inference configuration unavailable |

[Preview setup](../../supabase/README.md#preview-selection-inference)
