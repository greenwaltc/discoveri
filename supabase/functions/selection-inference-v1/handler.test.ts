import assert from "node:assert/strict";
import { test } from "node:test";

import { deserializeRecommendations } from "./recommendation_response.ts";
import { createSelectionInferenceHandler } from "./handler.ts";
import { asJsonObject } from "./json.ts";
import { OpenAIInferenceApi, parseOpenAIReasoningEffort } from "./openai_inference_api.ts";

const deserializer = { deserialize: deserializeRecommendations };

const settings = {
  apiKey: "fixture-provider-key",
  model: "fixture-model",
  reasoningEffort: "none",
} as const;
const selection = [
  { type: "song", name: "Lanterns", authorship: "Writer One", year: 1999 },
  { type: "album", name: "Lanterns Again", authorship: null, year: null },
  { type: "artist", name: "Lanterns Ensemble", authorship: null, year: null },
];
const recommendation = { type: "song", name: "Example", artist: "Performer", match: "strong", reason: "Layered vocals over a clipped groove." };
const output = JSON.stringify({ recommendations: [recommendation] });

function request(items: unknown[], direction?: unknown) {
  return new Request("https://example.invalid/functions/v1/selection-inference-v1", {
    method: "POST",
    headers: { apikey: "sb_publishable_fixture", "Content-Type": "application/json" },
    body: JSON.stringify({ selection: items, direction }),
  });
}

test("sends only populated facts, applies direction and returns ranked recommendations", async () => {
  const api = new OpenAIInferenceApi({ ...settings, reasoningEffort: "medium" }, async (url, options) => {
    const headers = new Headers(options?.headers);
    assert.equal(url, "https://api.openai.com/v1/responses");
    assert.equal(headers.get("Authorization"), "Bearer fixture-provider-key");
    assert.equal(headers.has("apikey"), false);
    const body = JSON.parse(String(options?.body));
    assert.equal(body.model, "fixture-model");
    assert.equal(body.store, false);
    assert.equal(body.max_output_tokens, 8_192);
    assert.deepEqual(body.reasoning, { effort: "medium" });
    assert.equal(body.text.format.strict, true);
    assert.equal(body.text.format.schema.properties.recommendations.maxItems, 10);
    assert.match(body.instructions, /musical preference/);
    assert.deepEqual(JSON.parse(body.input), {
      selection: [
        { ...selection[0], artist_credit: "Performer" },
        { type: "album", name: "Lanterns Again", subtype: "EP" },
        { type: "artist", name: "Lanterns Ensemble" },
      ],
      direction: "intimate vocals",
    });
    return Response.json({
      status: "completed",
      output: [
        { type: "reasoning" },
        { type: "message", role: "assistant", content: [
          { type: "output_text", text: output.slice(0, 4) },
          { type: "output_text", text: output.slice(4) },
        ] },
      ],
    });
  });
  const events: unknown[] = [];
  const handler = createSelectionInferenceHandler(api, deserializer, (event) => events.push(event));
  const response = await handler(request([
    { ...selection[0], id: "secret-id", artist_credit: "Performer", artwork: "extra" },
    { ...selection[1], subtype: "EP" },
    selection[2],
  ], " intimate vocals "));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.deepEqual(await response.json(), { recommendations: [recommendation], summary: "1. Example — Performer (song) · Strong match\nLayered vocals over a clipped groove." });
  assert.equal(events.length, 1);
  assert.doesNotMatch(JSON.stringify(events), /Lanterns|Writer One|fixture-provider-key/);
});

test("defaults to none and accepts the documented reasoning effort enum", () => {
  assert.equal(parseOpenAIReasoningEffort(undefined), "none");
  assert.equal(parseOpenAIReasoningEffort(" "), "none");
  for (const effort of ["none", "minimal", "low", "medium", "high", "xhigh", "max"]) {
    assert.equal(parseOpenAIReasoningEffort(effort), effort);
  }
  assert.equal(parseOpenAIReasoningEffort(" xhigh "), "xhigh");
  assert.equal(parseOpenAIReasoningEffort("ultra"), undefined);
});

test("rejects incomplete or malformed recommendation payloads", async () => {
  for (const raw of ["not JSON", "{}", ...[
    Array(11).fill(recommendation), [{ ...recommendation, match: "maybe" }],
    [{ ...recommendation, name: " " }], [{ ...recommendation, reason: null }],
  ].map((recommendations) => JSON.stringify({ recommendations }))]) {
    const handler = createSelectionInferenceHandler({ generateText: async () => raw }, deserializer);
    const response = await handler(request(selection));
    assert.equal(response.status, 502);
    assert.deepEqual(await response.json(), { error: "invalid_output" });
  }
});

test("keeps ten ranked results within the v1 display limit, including artist-only rows", async () => {
  const rows = Array.from({ length: 10 }, (_, index) => ({
    ...recommendation, name: String(index).padEnd(120, "x"),
    artist: "a".repeat(100), reason: "r".repeat(140),
  }));
  const artist = { type: "artist", name: "Another Ensemble", match: "partial", reason: "Shares the rhythm." };
  const recommendations = [...rows.slice(0, 9), artist];
  const handler = createSelectionInferenceHandler({
    generateText: async () => JSON.stringify({ recommendations }),
  }, deserializer);
  const result = await (await handler(request(selection))).json();
  assert.deepEqual(result.recommendations, recommendations);
  assert.match(result.summary, /10\. Another Ensemble \(artist\) · Partial match/);
  assert.ok(result.summary.length <= 4000);
});

test("a sparse seed and blank direction leave no empty prompt sections", async () => {
  const handler = createSelectionInferenceHandler({
    generateText: async (prompt) => {
      assert.deepEqual(JSON.parse(prompt.input), { selection: [{ name: "Sparse" }] });
      assert.doesNotMatch(prompt.instructions, /listener's direction/);
      return '{"recommendations":[]}';
    },
  }, deserializer);
  const response = await handler(request([{ name: "Sparse", subtype: " ", year: null }], " "));
  assert.deepEqual(await response.json(), { recommendations: [], summary: "No recommendations matched this selection." });
});

test("older selection requests omit type from the prompt", async () => {
  const legacySelection = [{ name: "Lanterns", authorship: "Writer One", year: 1999 }];
  const handler = createSelectionInferenceHandler({
    generateText: async (prompt) => {
      assert.deepEqual(JSON.parse(prompt.input), { selection: legacySelection });
      return output;
    },
  }, deserializer);
  assert.equal((await handler(request(legacySelection))).status, 200);
});

test("disabled and invalid requests avoid inference", async () => {
  let calls = 0;
  const api = { generateText: async () => { calls++; return "unexpected"; } };
  const handler = createSelectionInferenceHandler(api, deserializer);
  assert.equal((await createSelectionInferenceHandler(undefined, deserializer)(request(selection))).status, 503);
  for (const items of [
    [],
    Array(21).fill(selection[0]),
    [{ ...selection[0], year: "1999" }],
    [{ ...selection[0], type: "track" }],
    [{ ...selection[0], type: null }],
    [{ ...selection[0], year: 0 }],
    [{ ...selection[0], authorship: 22 }],
    [{ ...selection[0], name: " " }],
  ]) {
    assert.equal((await handler(request(items))).status, 400);
  }
  assert.equal((await handler(request(selection, 12))).status, 400);
  assert.equal((await handler(request(selection, "x".repeat(241)))).status, 400);
  assert.equal(calls, 0);
});

test("preflight succeeds and provider failures log a single sanitized event", async () => {
  const events: unknown[] = [];
  const api = new OpenAIInferenceApi(
    { ...settings, reasoningEffort: "high" },
    async (_url, options) => {
      assert.deepEqual(JSON.parse(String(options?.body)).reasoning, { effort: "high" });
      return new Response("raw provider diagnostics", { status: 429 });
    },
  );
  const handler = createSelectionInferenceHandler(api, deserializer, (event) => events.push(event));
  const preflight = await handler(new Request("https://example.invalid", { method: "OPTIONS" }));
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Headers"), "apikey, content-type");
  assert.equal(events.length, 0);
  const response = await handler(request(selection));
  assert.equal(response.status, 429);
  assert.deepEqual(await response.json(), { error: "provider_busy" });
  assert.equal(events.length, 1);
  assert.match(JSON.stringify(events), /provider_busy/);
  assert.match(JSON.stringify(events), /"provider.http.status_code":429/);
  assert.doesNotMatch(JSON.stringify(events), /raw provider diagnostics|Lanterns|fixture-provider-key/);
});

test("invalid provider envelopes, refusals and timeouts have distinct failure codes", async () => {
  const outcomes = [
    { status: 502, code: "invalid_output", detail: "invalid_response_envelope", send: async () => new Response("not JSON") },
    { status: 502, code: "invalid_output", detail: "output_token_limit", send: async () => Response.json({
      status: "incomplete", incomplete_details: { reason: "max_output_tokens" },
    }) },
    { status: 502, code: "invalid_output", detail: "incomplete_response", send: async () => Response.json({
      status: "incomplete", incomplete_details: { reason: "raw provider diagnostics" },
    }) },
    { status: 502, code: "invalid_output", detail: "invalid_recommendations", send: async () => Response.json({
      status: "completed", output: [
        { type: "message", role: "assistant", content: [{ type: "output_text", text: '{"recommendations":"raw provider diagnostics"}' }] },
      ],
    }) },
    { status: 502, code: "invalid_output", detail: "model_refusal", send: async () => Response.json({
      status: "completed", output: [
        { type: "message", role: "assistant", content: [{ type: "refusal" }] },
      ],
    }) },
    { status: 504, code: "provider_timeout", send: async () => {
      throw new DOMException("provider details", "TimeoutError");
    } },
  ];
  for (const { status, code, detail, send } of outcomes) {
    const events: unknown[] = [];
    const handler = createSelectionInferenceHandler(
      new OpenAIInferenceApi(settings, send),
      deserializer,
      (event) => events.push(event),
    );
    const response = await handler(request(selection));
    assert.equal(response.status, status);
    assert.deepEqual(await response.json(), { error: code });
    assert.equal(events.length, 1);
    assert.equal(asJsonObject(events[0])?.["error.detail"], detail);
    assert.doesNotMatch(JSON.stringify(events), /raw provider diagnostics|provider details|Lanterns/);
  }
});
