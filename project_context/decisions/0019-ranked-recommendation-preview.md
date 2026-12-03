# 0019. Return ranked recommendations from selection inference

**Accepted · 2026-12-02**

The local preview uses a version-controlled prompt and response schema bundled with the edge function. A cold-start request contains selected catalog facts and one optional musical direction. The model returns ranked entities with match strength and a listening cue. The edge function validates the structured response and formats the existing v1 summary for clients. This makes the ranked items usable by other engines while keeping template tuning in one place.

This revises the interim pass-through response in [ADR 0018](0018-selection-inference-proxy.md). Revisit candidate identity when graph retrieval or catalog resolution is introduced. [Inference contract](../../contracts/selection-inference/README.md) · [Design notes](../../project_plan/recommendation-prompt.md)
