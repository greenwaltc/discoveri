# Search RPC contract

Call `search_catalog_v1` through the Supabase Data API with named JSON arguments. Anonymous and signed-in callers use the same read-only interface. Every successful call returns a single JSON object with results from one published catalog generation.

The repository stores the JSON Schema definitions and test fixtures as YAML. Load the fixtures as data and encode their payloads as JSON when calling Supabase.

## Request

| Argument | Rule |
|---|---|
| `query_text` | Required non-null string. Treat the text as literal input. |
| `per_type_limit` | Optional non-null signed 32-bit integer. Omit it for five results per group. Clamp supplied values below 1 to 1 and values above 20 to 20. |

Trim Unicode White_Space from both ends before measuring length. For consistent behavior across Dart and PostgreSQL, use U+0009–U+000D, U+0020, U+0085, U+00A0, U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F and U+3000. Count Unicode scalar values before search normalization. A supplementary character counts as one and a combining mark counts separately.

After validating the arguments, return three empty arrays for a trimmed query shorter than two characters. Accept lengths 2–128 inclusive. Reject longer input with SQLSTATE `22023`. Missing, null or wrongly typed arguments also fail. If explicit null reaches the function, reject it with `22023`. A validation or transport failure takes the error path. A successful search with no matches returns empty arrays.

The [request schema](request.schema.yaml) validates the JSON argument shape. Trimmed length and the effective result limit are RPC behavior.

## Successful response

The [response schema](response.schema.yaml) defines all required fields. Every response includes `songs`, `albums` and `artists` as arrays. Array position is rank within a group. Exact entity matches precede partial and fuzzy matches. Break ties consistently and return each MBID at most once per group before applying the effective limit independently to each group.

| Array | MusicBrainz entity | `subtype` | `artist_credit` |
|---|---|---|---|
| `songs` | Recording | `Recording` | Credited display text |
| `albums` | Release group | `Album` or `EP` | Credited display text |
| `artists` | Artist | MusicBrainz artist type, or `Unknown` when absent | JSON `null` |

Each hit has a lowercase UUID string in `mbid` and the original title or name in `display_name`. Preserve accents, spelling, credited artist order and join phrases. The group and MBID give Flutter the entity link. Clients tolerate new response fields. Keep these v1 fields and semantics available to installed clients. Use a new version for breaking changes.

A song may also carry `artwork_release_mbid`, the UUID of a release containing that recording. Its absence selects the song placeholder. Albums and EPs use their existing release-group MBID for artwork.

## Shared examples

Use the synthetic catalog and request cases to seed SQL tests and drive Flutter fakes. The catalog contains response-shaped hits and aliases for test setup. In the cases, `response` is a successful RPC payload and `sqlstate` is the expected RPC error after accepted arguments reach the function. Invalid argument examples exercise the request schema separately. [Example catalog](examples/catalog.yaml) · [RPC cases](examples/cases.yaml) · [Invalid requests](examples/invalid-requests.yaml)

Run from the repository root with the [pinned toolchain](../../project_plan/local-development.md#install-the-project-clis).

```sh
task contracts:search:check
```

This validates both schemas and the checked-in examples. Live SQL, ranking and grants need tests against the migrated database. [Search plan](../../project_plan/search.md) · [Search standards](../../standards/components/search.md)
