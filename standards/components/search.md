# Search interface and relevance

The Flutter repository returns an ordered list of typed hits. Preserve display spelling, source, kind, opaque entity ID, optional release subtype and artist credit. Distinguish a successful empty response from an error. Send the trimmed input in the RPC request. The catalog reader normalizes text and resolves canonical identities before returning the ranked list.

Rank all returned artists, albums and songs together before applying the final limit. Preserve server order in Flutter. Use typed MBIDs for selection and MusicBrainz destinations. Use the judged query set to evaluate candidate recall, top-result accuracy, graded relevance and unwanted duplicate rows. Measure representative and full-catalog retrieval when work on the Elasticsearch implementation path resumes. [Active search plan](../../project_plan/search.md) · [Elasticsearch roadmap](../../project_plan/elasticsearch-roadmap.md)
