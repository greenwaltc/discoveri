# 0015. Show representative release artwork in search results

**Accepted · November 26, 2026**

Flutter fetches 250-pixel front covers directly from the Cover Art Archive as rows enter view. Albums and EPs use their release-group MBID. Songs keep their recording MBID for navigation and may carry a separate release MBID for artwork. Artists and unavailable images show the entity icon. Image loading is independent of ranking, publication and search latency.

The weekly importer considers every release containing the exact recording, including singles. Prefer official status, then earliest known MusicBrainz date (an unknown date sorts last within its status), then ascending release MBID. A missing image on the selected release uses the placeholder. Discoveri stores only the reference, which keeps image storage and serving costs outside the project.

Public display rights remain an open release consideration. [Cover Art Archive](https://coverartarchive.org/) · [API](https://musicbrainz.org/doc/Cover_Art_Archive/API) · [Search contract](../../contracts/search/README.md)
