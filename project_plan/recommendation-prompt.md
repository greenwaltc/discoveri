# Recommendation prompt working notes

These notes guide the design of the model input and ranked recommendation output. The cold-start preview uses the [editable templates](../supabase/functions/selection-inference-v1/templates/recommendations.ts) to recommend music from a selection. Graph retrieval, candidate reranking and era or tier filters are future work. [Selection inference contract](../contracts/selection-inference/README.md)

## Listener experience

- Use the listener's chosen artists, albums, and songs as seeds. The long-term plan is to recommend from a graph using personalized PageRank, with model recommendations available while the graph is sparse. Judge both approaches by how well the results reflect the intended musical blend.
- Use ten recommendations as a working upper limit. The listener wants the blend to carry through the list, including the later positions. In the example with a clipped drum-machine groove, hazy synth chords, and intimate vocals, all ten should carry elements of all three when enough good matches exist.
- Provide one optional field for a musical direction in the listener's own words. It can add a quality absent from the seeds. For two instrumental electronic seeds and a request for intimate female vocals, rank a vocal track that carries forward their electronic figures above a closer instrumental match.
- When four candidates convincingly express the blend and six eligible candidates express it partially, show all ten. Rank the weaker matches lower and give the listener a visual signal of their weaker fit.
- Desired filters include music era and musician tier (1, 2, or 3). Tier definitions and how filters apply across entity types remain open.

## Evidence for the graph

The original graph proposal derives pairwise relationships among the submitted seeds. Preserve the bucket so the relationships can be traced to a single selection. The listener also endorsed capturing actions after recommendations appear. For example, linking a save or subsequent selection to the result, its position, and the original request would allow later analysis of which discoveries worked for which blends. The choice of events and edge weights remains open.

## Ranking an existing result set

The musical direction is optional in the inference prompt. When it is absent, the seeds and selected filters are sufficient to request recommendations. When a listener supplies a direction, the graph engine applies the parts it understands. If any part remains unresolved, AI helps rank the candidates already retrieved by considering that part in the context of the full request. For example, the graph engine might recognize “female vocals” and pass “intimate” to the model. In this role the model can only reorder supplied candidates. The earlier cold-start use case allows the model to propose recommendations itself.

Apply the ten-result display limit after reranking the eligible candidate pool. The optional direction can change which candidates appear. For example, a track initially ranked eighteenth that connects to both seeds can enter the top ten on the strength of its fit to “intimate.”

## Open prompt decisions

- Whether listeners can mark a direction required or preferred, and how each engine should determine match strength for display.
