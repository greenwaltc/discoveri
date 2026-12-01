# MusicBrainz core source contract

Supported format is MusicBrainz schema sequence **31**, confirmed from the first 8 MiB of the dated `20261128-002205` export. Its `TIMESTAMP` is `2026-11-28 00:22:06.607977+00`. Verify detached `SHA256SUMS.asc` with the MusicBrainz data-dump signing key, then match the single `mbdump.tar.bz2` entry against the complete file. The archive stores metadata at its root and table data at `mbdump/<table>`. The core dump is CC0. [Dated export](https://data.metabrainz.org/pub/musicbrainz/data/fullexport/20261128-002205/) · [MusicBrainz downloads](https://musicbrainz.org/doc/MusicBrainz_Database/Download)

The exporter uses PostgreSQL text COPY in physical column order. The scratch schema records that order. For `track`, the loader validates the twelve-field wire layout and forwards the recording and medium fields to typed PostgreSQL COPY with their original escapes and null markers. Other members load in their original column order. Review the layouts against the production revision for every newly supported schema sequence. [Pinned exporter](https://github.com/metabrainz/musicbrainz-server/blob/c295efc8f92abac84baaf0931180f37f03c37ba4/lib/MusicBrainz/Script/DatabaseDump.pm) · [Pinned upstream DDL](https://github.com/metabrainz/musicbrainz-server/blob/c295efc8f92abac84baaf0931180f37f03c37ba4/admin/sql/CreateTables.sql) · [PostgreSQL COPY](https://www.postgresql.org/docs/17/sql-copy.html)

| Tables | Catalog fields and relationships |
|---|---|
| `artist`, `artist_type`, `artist_gid_redirect` | Artist MBID, name, subtype and verified allowlist replacements |
| `recording` | Song MBID, canonical title and artist credit, including recordings without tracks |
| `release_group`, `release_group_primary_type` | Album/EP MBID, title, artist credit and primary type |
| `artist_alias`, `recording_alias`, `release_group_alias` | Entity IDs and alias text, retaining one occurrence of each name |
| `artist_credit_name` | Credit ID, position, artist ID, credited spelling and join phrase |
| `track`, `medium`, `release`, `release_status` | Recording-to-edition membership, official recordings and Album/EP groups, and the chosen edition’s release group for artwork |
| `release_country`, `release_unknown_country` | Partial dates for ranking releases when choosing artwork |

Select the earliest MusicBrainz release event with missing date parts last within an edition. When comparing editions, apply Discoveri’s ISO partial-date ordering to those selected dates. [Pinned event ordering](https://github.com/metabrainz/musicbrainz-server/blob/c295efc8f92abac84baaf0931180f37f03c37ba4/lib/MusicBrainz/Server/Data/Release.pm#L1648)

Official membership considers all editions in the verified snapshot. An official single counts for its recordings. Its release group falls outside the Album/EP search scope. One positive key records membership even when multiple editions qualify. The worker compares sorted typed identities for each committed range before using the facts for search.
