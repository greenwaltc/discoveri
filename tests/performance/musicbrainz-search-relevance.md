# MusicBrainz search relevance

The [frozen judgments](musicbrainz-search-judgments.json) pin the core snapshot and checksum and the canonical dump and checksum. The 132 judged submissions cover 113 families. The evaluation takes 100 held-out families and retains 13 exact-title families for a later check. Family IDs and queries come from the submitted portion of the [search surface](../../project_plan/search.md#reference-search-fixture). Provider ranks played no role in assigning identities.

To resolve an intent, look up artist names and aliases, entity titles, and performer credits in the pinned core snapshot. When several recording IDs match, use the fixture's album as evidence where the chosen edition confirms it. Use the pinned redirect and confirm that its target exists in the core snapshot. Multiple plausible destinations without sufficient edition evidence stay unjudged. Of the 227 held-out submissions, 95 lack a resolved single typed intent in this set. That count includes ambiguity, insufficient edition evidence, and failed title or credit joins. It does not establish the number of catalog gaps.

The seed smoke benchmark measured both historical readers with an artist, an album that shares its title with a track, and an artist-and-song query. For each reader, the two passes produced identical typed candidate and mixed result order, Recall@25 of **1.00**, and MRR@15 of **0.8333**. This is a runner check on the small seed catalog. The frozen evaluation uses the pinned snapshot and reports its own denominators and result order.

```sh
task search:relevance:smoke
task search:relevance -- --mode baseline --version v2
```

Set `RELATIONAL_DATABASE_URL` to the local disposable evaluation database for the second command. Historic scoring lifts the candidate cap in temporary copies of the reader functions and preserves original mixed-list positions. Candidate scoring counts distinct resolved identities of the intended type. Baseline redirect coverage in the fixture extends to recording candidates inspected when adjudicating the held-out case set. The live canonical route uses the current staged mapping and the same typed candidate path for its diagnostic.
