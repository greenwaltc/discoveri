# Selection inference v1

Send JSON to `POST /functions/v1/selection-inference-v1`. Flutter supplies the Supabase publishable key in `apikey`. The local preview accepts requests without a user session and supports browser preflight through `OPTIONS`.

```json
{
  "selection": [
    {
      "type": "song",
      "name": "Lanterns",
      "authorship": "Writer One, Writer Two",
      "year": 1999
    },
    {
      "type": "album",
      "name": "Lanterns Again",
      "authorship": null,
      "year": null
    }
  ]
}
```

Send 1–20 items and up to 64 KiB of JSON. Flutter sends `type` as `song`, `album`, or `artist` for each item. Older callers can omit it. Unsupported values, including null, return `invalid_selection`. `name` and non-null `authorship` each contain 1–240 Unicode code points with at least one non-whitespace character. Authorship means known songwriters or composers. Use `null` for missing writing credits or year. A year, when available, is an integer from 1 to 9999. Flutter uses an album’s release year and the containing release’s year for a track. The Spotify search response gives artist credits, which are used for display and ranking. Its search objects lack writing credits, so its results have null authorship. [Spotify Search API](https://developer.spotify.com/documentation/web-api/reference/search)

The inference function passes the name, authorship, year, and supplied entity type to the model in selection order. The success response is HTTP 200 with `{"summary":"..."}`. The OpenAI adapter extracts completed assistant text from the Responses API envelope, up to 4,000 UTF-16 code units. The prompt response deserializer passes that text through verbatim. Errors return a JSON `error` code. The gateway can return its own authentication errors. The client only retries on an explicit action.

| Status | Meaning |
|---|---|
| 400 or 415 | Invalid selection or unsupported request content type |
| 405 | Unsupported request method |
| 429 | Inference provider rate limit |
| 502 or 504 | Provider failure, invalid output, or timeout |
| 503 | Inference configuration unavailable |

[Preview setup](../../supabase/README.md#preview-selection-inference)
