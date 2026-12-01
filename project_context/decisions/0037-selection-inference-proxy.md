# 0037. Proxy selection inference through Supabase

**Accepted · 2026-11-30**

Use a Supabase Edge Function for the Flutter inference preview. The function makes one short outbound OpenAI Responses API call per submitted selection. Supabase supplies the app's environment endpoint and function hosting. Keep the provider key and model configuration server-side.

Accept anonymous requests for the initial preview and defer authorization design. Bound each request with an input limit, an output token cap, and a short upstream timeout. The preview returns a text summary. Public exposure of a configured endpoint makes inference available to any caller that can reach it. Revisit abuse prevention and shared limits before public rollout.

Keep the Flutter repository independent of the HTTP implementation. Reassess Cloud Run if measured cost, latency, longer-running work, or networking requirements justify a move. Compare inference tokens and proxy execution costs separately.

[Existing session selection](0032-session-selection.md) · [Inference contract](../../contracts/selection-inference/README.md) · [Supabase invocation pricing](https://supabase.com/docs/guides/platform/manage-your-usage/edge-function-invocations) · [Cloud Run pricing](https://cloud.google.com/run/pricing)
