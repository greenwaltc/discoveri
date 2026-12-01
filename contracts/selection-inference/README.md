# Selection inference v1

Send JSON to `POST /functions/v1/selection-inference-v1`. Flutter supplies the Supabase project publishable key in `apikey`. The function accepts anonymous requests without a user session. Browser calls can preflight with `OPTIONS`.

```json
{
  "selection": [
    {
      "type": "song",
      "mbid": "da110000-1111-4111-8111-000000000001",
      "display_name": "Lanterns",
      "subtype": "Recording",
      "artist_credit": "Écho"
    }
  ]
}
```

Send 1–20 items and up to 64 KiB of JSON. Item identities are unique by `(type, mbid)`. Types are `song`, `album` and `artist`. EPs have type `album`. IDs use lowercase MusicBrainz UUID syntax. Titles and artist credits have a 240-character limit and subtypes have an 80-character limit, counted in Unicode code points. Use null artist credit for artists. The server sends only these five catalog fields to the provider, in the supplied order.

Success returns HTTP 200 with `{"summary":"..."}`. The summary is plain text with a limit of 4,000 UTF-16 code units. Errors return a JSON `error` code. The gateway can return its own authentication errors. A call can incur inference charges, so the client retries only on an explicit user action.

| Status | Meaning |
|---|---|
| 400 or 415 | Invalid selection or unsupported request content type |
| 405 | Unsupported request method |
| 429 | Model provider rate limit |
| 502 or 504 | Provider failure, invalid output, or timeout |
| 503 | Inference configuration unavailable |

[Preview setup](../../supabase/README.md#preview-selection-inference)
