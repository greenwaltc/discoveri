# 0015. Show representative release artwork in search results

**Accepted · 2026-11-26**

Flutter fetches 250-pixel Cover Art Archive front covers as rows enter view. Albums/EPs use group MBIDs. Songs navigate by recording MBID and can carry a release MBID for art. Artists and missing art use entity icons. Fetches stay independent of search, ranking and publication.

Choose artwork from all releases containing the exact recording, including singles. Rank official first, then earliest known date with unknown last, then MBID. Store only the reference. Public display rights remain open.

[Cover Art Archive](https://coverartarchive.org/) · [API](https://musicbrainz.org/doc/Cover_Art_Archive/API) · Search contract (`contracts/search/README.md` at `23cbd88`)

[0033](0033-release-group-artwork.md) updates the song cover preference and retains this edition ranking.
