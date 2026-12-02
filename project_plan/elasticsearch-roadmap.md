# Elasticsearch music search roadmap

The first release should let a listener type into Discoveri’s Flutter search box and quickly recognize the artist, album, EP, or recording they meant. Spotify and Apple Music are references for the results a listener would expect. The starting inputs are a MusicBrainz snapshot, Elasticsearch, and the Flutter UI. The catalog pipeline, search interface, and ranking policy are open design choices.

Develop and test on a **representative subset of MusicBrainz** through milestone 5. Use the preserved Supabase catalog as the MusicBrainz source for a repeatable subset from a dated snapshot. Include popular and obscure artists, ambiguous names and titles, and the aliases, credits, editions, and recordings needed to judge those cases. Include plausible competing results so the subset can expose ranking mistakes. Start full-dataset testing only after the catalog build, retrieval, ranking, and Flutter search pass their subset checks. Then rerun the same checks against the entire snapshot and test performance at full scale. [Catalog source](catalog.md)

## 1. Define what a good result looks like

Start with a listener and a search surface. A useful first target is non-personalized US English catalog search. Collect examples from Spotify and Apple Music separately, recording the storefront, date, account context, and whether the result appeared while typing or after submission. Where the services disagree, allow multiple good answers. Mark reference results missing from MusicBrainz so catalog gaps can be counted separately.

The [reference search fixture](../scripts/data/search-surface.json) contains the artist roster, core release tracklists, and an ordered queue for the two services. Follow the [capture instructions](search.md#capture-reference-results) to add observations and resume an interrupted pass.

**Milestone reached when** there is a judged set of roughly 200–500 queries to start, with tuning and held-out portions and agreed targets for relevance and time to visible results. Include familiar and obscure artists, ambiguous titles, short prefixes, misspellings, alternate scripts, new releases, and explicit versions. Keep all variants of a query in the same portion so tuning on a full title cannot give away its held-out prefixes.

## 2. Build a catalog a listener would recognize

Use MusicBrainz artists for artist identities, release groups for albums and EPs, and recordings for songs. Carry canonical names, localized aliases, spelling hints, credited artists, and release context into the search documents. Show one album row per release group and favor a representative official edition for artwork or tracklist context. Use release status to identify bootlegs and release-group secondary types to recognize compilations and live albums. [MusicBrainz aliases](https://musicbrainz.org/doc/Aliases) · [Release groups](https://musicbrainz.org/doc/Release_Group) · [Release status](https://musicbrainz.org/doc/Release)

Group tracks that share a recording MBID. Require stronger evidence than matching artist and cleaned title to group recordings with different MBIDs. Live performances, remixes, and distinct edits should remain findable when requested. Keep edition and version qualifiers searchable alongside the base title. [MusicBrainz recordings](https://musicbrainz.org/doc/Recording)

**Milestone reached when** a representative catalog sample can be rebuilt from a dated snapshot, and a reviewer can trace each displayed row to its MusicBrainz identity. Inspect both kinds of error: one item appearing repeatedly and distinct performances being merged.

## 3. Establish an Elasticsearch retrieval baseline

Start with a text-only baseline using Elasticsearch’s BM25 scoring and explicit signals for exact names and titles, aliases, and phrase matches. Keep display spellings intact and add matching forms for case, accents, and punctuation, such as `Beyoncé` and `Beyonce` or `AC/DC` and `ACDC`. Index specific aliases when punctuation stands for a letter, such as `Pink` for `P!nk`. Test prefix matching as the listener types and use fuzzy matching as a fallback for misspellings.

Retrieve plausible candidates from all three entity types before final ordering. Make titles and credited artist names searchable together in either order, and include album titles as secondary evidence for recording searches. For example, `Violator Dep` should retrieve Depeche Mode’s album even though the listener stopped partway through the artist name. [Elasticsearch retrieval and ranking](https://www.elastic.co/docs/solutions/search/ranking) · [Search as you type](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/search-as-you-type)

**Milestone reached when** the team can measure candidate recall at a fixed pool size for each query type. Save the baseline ordering and identify whether each major miss comes from the catalog, retrieval, or ordering.

## 4. Rank artists, albums, and songs together

Build one ordering from the candidates. Give strong weight to evidence that explains the whole query, such as an exact artist name, a title plus its credited artist, or a requested version. Calibrate scores across entity types against judged queries. For `Rolling Stones`, the band should lead credible title matches. For `Radiohed`, the artist should lead recordings that match through their artist credit alone. For `Violator`, aim for one prominent row for the Depeche Mode album while retaining distinct relevant alternatives.

### First ranking formula

Use Gemini’s multiplicative approach as a baseline, with one logarithm for diminishing returns and a cap on the popularity boost. Apply it only to candidates that already satisfy the text retrieval query.

$$
P(d) = \min\!\left(1, \frac{\ln(1 + L(d))}{\ln(1 + C_t)}\right),
\qquad
\operatorname{Score}(q,d) = T(q,d)\,[1 + w\,P(d)]
$$

- $T(q,d)$ is the text score for query $q$ and candidate $d$. Start with BM25 and boosts for evidence such as an exact name or title, a title plus its artist, or a requested version. Use judged tuning queries to calibrate the scores across artists, release groups, and recordings before blending them. Raw BM25 scores from different retrieval queries or indices can be on different scales.
- $L(d)$ is the all-time ListenBrainz unique listener count for the candidate’s MusicBrainz identity. Check coverage and bulk availability by entity type. Keep missing counts marked as unknown and give them $P(d)=0$, so they retain their full text score. A type without usable coverage gets a neutral boost. [ListenBrainz popularity data](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html)
- $C_t>0$ is the count at which the boost reaches its cap for entity type $t$. Try the 95th percentile of known positive counts for that type in the development subset. Keep it fixed across queries within an evaluation run.
- $w\ge 0$ is the maximum fractional boost. With an illustrative $w=0.10$, a candidate that reaches the cap can move from $9.5$ to $10.45$ and overtake an unboosted result at $10$. A candidate at $8$ can reach only $8.8$.

Compute $P(d)$ when building the index. Elasticsearch’s `function_score` can apply the multiplier when the calibrated text score is available there. The same calculation can run in the final reranker if that is where scores from the three entity types are combined. [Elasticsearch function scoring](https://www.elastic.co/search-labs/blog/function-score-query-boosting-profit-popularity-elasticsearch)

Compare $w=0$ with small positive weights on the same candidate pools. Select the weight on the tuning queries and evaluate it on the held-out queries. Check whether the boost helps ambiguous searches while preserving strong matches for lesser-known artists, new releases, and explicitly requested versions. Evaluate recent popularity separately if the data supports it.

**Milestone reached when** held-out results meet the agreed relevance targets. Score first-result accuracy for clear intent, graded relevance across the first five results (NDCG@5), and unwanted duplicate rows. Compare against the text baseline and each reference service, and report regressions for lesser-known artists, new releases, and version-specific searches. Keep a signal only when its measured gains justify its tradeoffs.

## 5. Put ranked search in the Flutter UI

Connect the search box to the chosen ranker through a read-only search API. Return enough information for the listener to distinguish a band from a same-title album or track and select the intended item. Try real typing sessions on a device, including quickly extending, deleting, or correcting a query.

**Milestone reached when** a listener can find and select the judged items end to end, the results always correspond to the latest input, and the measured time from typing to visible results meets the target set in milestone 1.

## 6. Qualify the full catalog for a pilot

Once the subset passes the earlier milestones, build the full catalog from the same snapshot and repeat the relevance and end-to-end Flutter checks. The full catalog introduces competitors that a subset can miss. Measure response latency under realistic concurrent typing, index build time, storage, and operating cost. Rehearse refreshing the catalog while search is in use, recovering from a failed build, and restoring a known-good index and ranking configuration.

Start the pilot when the full-catalog evaluation meets the agreed quality and latency targets, the operating cost is acceptable, and recovery has been demonstrated. Carry the largest remaining relevance misses into the pilot and track whether listeners select a result, reformulate the query, or leave without finding a match.
