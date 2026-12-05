# Search RPC contract

Supabase exposes `search_catalog_v2(query_text, result_limit = 15)` and `search_catalog_v1` through the Data API. Anonymous and signed-in callers use the same read-only interface. The checked-in schemas and historical ranking fixtures use YAML. Requests and responses use JSON.

Both RPCs use the same arguments, result fields and limits. For a prepared generation and eligible longer query, v2 favors hits that cover distinct query terms across one title or alias and one individual credited spelling within the same tier. Within full text it then prefers a phrase contained in one title, name, or alias, followed by the shortest span covering the query terms in one such field. Within the eligible typo tier it prefers higher word similarity. Short queries and generations without a selected ranking revision use v1 ordering. [Artist/title cases](examples/artist-title.yaml) · [Text-quality cases](examples/text-quality.yaml)

With release context selected, longer v2 queries break remaining ties by requested live/remix version, then official edition membership. A recording qualifies through any official edition containing it. An Album/EP qualifies through any of its editions. Alias evidence affects rank while the response and artwork use the canonical entity. [Release-context cases](examples/release-context.yaml)

## Request

| Argument | Rule |
|---|---|
| `query_text` | Required non-null string. Search treats the text literally. |
| `result_limit` | Optional non-null signed 32-bit integer. The default is 15 total results. Clamp supplied values to 1–20. |

Trim Unicode White_Space before counting scalar values. Dart and PostgreSQL use U+0009–U+000D, U+0020, U+0085, U+00A0, U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F and U+3000. A supplementary character counts as one scalar, and a combining mark counts separately.

After validating the arguments, accept query lengths 2–128 inclusive. Shorter input returns `{"results":[]}`. Input longer than 128 scalars fails with SQLSTATE `22023`. Missing, null or wrongly typed arguments fail. Explicit null and invalid types that reach the function fail with `22023`. A validation or transport failure takes the error path. A successful search without matches returns an empty array. [Request schema](request.schema.yaml)

## Response and rank

The RPC returns one object with a `results` array from one published generation. Array position gives the global rank. Every hit has `type`, `mbid`, `display_name`, `subtype`, and `artist_credit`. The lowercase UUID and type identify the entity. Preserve the original name, spelling, accents, credited artist order and join phrases.

| Type | MusicBrainz entity | Subtype | Artist credit |
|---|---|---|---|
| `song` | Recording | `Recording` | Credited display text |
| `album` | Release group | `Album` or `EP` | Credited display text |
| `artist` | Artist | MusicBrainz artist type, or `Unknown` | JSON `null` |

A song may include `artwork_release_mbid`, the UUID of the chosen edition containing that recording, and `artwork_release_group_mbid`, the UUID of that edition’s release group. Flutter prefers the group cover. Albums and EPs use their own release-group MBID, so they share a thumbnail URL with songs mapped to that group. An older generation can return only the edition field. If the resolved thumbnail is unavailable, Flutter shows the entity icon.

Rank exact entity matches, entity prefixes, artist-credit matches, and complete full-text matches in that order. For prepared v2 queries of at least four scalars, exact artist matches rise within the first tier, with a leading English `The` optional for artist names. A dominant exact album can occupy the list when it has official release context, at least 16 mapped editions and four times the next exact album's mapped editions, and every exact artist candidate has fewer than 25 credited album entries. Each supporting count is capped at 128.

A prepared v2 multiword query can match an unfinished final word of at least three alphanumeric characters after complete full-text matches. Eligible single-token typo matches follow. Media hits with the same normalized title, subtype, ordered artist IDs and available version flags share one result. Hits without credited artist IDs keep their individual identities. Keep the strongest match for each result before applying the global limit, and break ties by ascending MBID and then type. Clients tolerate additional response fields. [Response schema](response.schema.yaml)

## Canonical publication

Once a validated canonical revision is selected, both RPCs resolve recordings to the terminal representative before applying their result limit. A version title can retrieve its representative. The row uses the representative's MBID, title and performer credit. Unmapped recordings and distinct same-title releases or artists remain eligible. The canonical ranker uses the strongest matching source text evidence within each tier. Edition counts and discography size do not contribute to the score. Album rows can include `canonical_release_mbid` as representative edition context. The release-group MBID remains the row identity.

## Verification

Run `task contracts:search:check` and `task search:integration` for the historical compatibility fixtures. Run `task search:canonical:integration` to verify canonical identities, same-core switch and rollback through both HTTP paths. The integration tasks start and stop their own disposable Supabase projects. [V1 ranked cases](examples/ranked.yaml) · [Parallel ranking cases](examples/artist-title.yaml) · [Invalid requests](examples/invalid-requests.yaml) · [Search plan](../../project_plan/search.md) · [Search standards](../../standards/components/search.md)
