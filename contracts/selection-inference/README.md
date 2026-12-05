# Selection inference v1

Send JSON via `POST /functions/v1/selection-inference-v1`. Set `apikey` to the Supabase publishable key. Local preview allows anonymous requests and browser `OPTIONS` preflight.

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

Send 1–20 items and up to 64 KiB of JSON. Each item requires a nonblank `name`. Flutter supplies `type` (`song`, `album` or `artist`). Older callers can omit it. `artist_credit` names performers and `authorship` names known writers or composers. Flutter uses the MusicBrainz search result's resolved title and ordered performer credit. Release year and writing credits are optional catalog facts. Optional `subtype` can distinguish an EP or compilation. Text inputs are limited to 240 Unicode code points each. A supplied year must be an integer from 1 to 9999.

Prompt facts retain selection order. Omit absent, null or blank optional descriptions and absent or null years. Absent, null or blank `direction` also removes its ranking instruction. Exclude provider IDs, URLs and artwork.

## Ranked response

The model returns 0–10 ordered suggestions pending future catalog verification. Songs and albums include a separate performing `artist`. Each item has a listening cue and request-relative `strong` or `partial` label. The Edge Function validates output and generates the display `summary`.

```json
{
  "recommendations": [
    {"type":"song","name":"Example Song","artist":"Example Artist","match":"partial","reason":"Carries the clipped groove, with a brighter vocal delivery."}
  ],
  "summary":"1. Example Song — Example Artist (song) · Partial match\nCarries the clipped groove, with a brighter vocal delivery."
}
```

Edit the instructions, optional direction clause and OpenAI response schema in the [recommendation templates](../../supabase/functions/selection-inference-v1/templates/recommendations.ts). Function imports this module into its bundle. Wording changes use the same release process as function code. When changing response fields, update the [response reader](../../supabase/functions/selection-inference-v1/recommendation_response.ts), this contract and the [handler tests](../../supabase/functions/selection-inference-v1/handler.test.ts) together. Use a model that supports the [OpenAI structured output format](https://developers.openai.com/api/docs/guides/structured-outputs).

Errors return a JSON `error` code. The gateway can return its own authentication errors. Client retries only on explicit action.

| Status | Meaning |
|---|---|
| 400 or 415 | Invalid selection or unsupported request content type |
| 405 | Unsupported request method |
| 429 | Inference provider rate limit |
| 502 or 504 | Provider failure, invalid output, or timeout |
| 503 | Inference configuration unavailable |

[Preview setup](../../supabase/README.md#preview-selection-inference)
