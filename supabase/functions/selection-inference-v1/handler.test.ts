import assert from "node:assert/strict";
import { test } from "node:test";

import { createSelectionInferenceHandler } from "./handler.ts";
import { PassthroughPromptResponseDeserializer } from "./inference.ts";
import { OpenAIInferenceApi, parseOpenAIReasoningEffort } from "./openai_inference_api.ts";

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
const deserializer = new PassthroughPromptResponseDeserializer();

function request(items: unknown[]) {
  return new Request("https://example.invalid/functions/v1/selection-inference-v1", {
    method: "POST",
    headers: { apikey: "sb_publishable_fixture", "Content-Type": "application/json" },
    body: JSON.stringify({ selection: items }),
  });
}

test("passes types and selection facts through the API in order and returns the text unchanged", async () => {
  const output = '  {"something":"new"}\n';
  const api = new OpenAIInferenceApi(settings, async (url, options) => {
    const headers = new Headers(options?.headers);
    assert.equal(url, "https://api.openai.com/v1/responses");
    assert.equal(headers.get("Authorization"), "Bearer fixture-provider-key");
    assert.equal(headers.has("apikey"), false);
    const body = JSON.parse(String(options?.body));
    assert.equal(body.model, "fixture-model");
    assert.equal(body.store, false);
    assert.equal(body.max_output_tokens, 600);
    assert.deepEqual(body.reasoning, { effort: "none" });
    assert.match(body.instructions, /distinguish songs, albums, and artists/);
    assert.deepEqual(JSON.parse(body.input), { selection });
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
    ...selection.slice(1),
  ]));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.deepEqual(await response.json(), { summary: output });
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

test("handler depends only on the API and deserializer interfaces", async () => {
  const seen: string[] = [];
  const handler = createSelectionInferenceHandler({
    generateText: async () => "raw",
  }, {
    deserialize: (response) => {
      seen.push(response);
      return "stub result";
    },
  });
  assert.deepEqual(await (await handler(request(selection))).json(), { summary: "stub result" });
  assert.deepEqual(seen, ["raw"]);
});

test("older selection requests omit type from the prompt", async () => {
  const legacySelection = [{ name: "Lanterns", authorship: "Writer One", year: 1999 }];
  const handler = createSelectionInferenceHandler({
    generateText: async (prompt) => {
      assert.deepEqual(JSON.parse(prompt.input), { selection: legacySelection });
      return "Legacy result";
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
    [{ ...selection[0], authorship: "" }],
    [{ ...selection[0], name: " " }],
  ]) {
    assert.equal((await handler(request(items))).status, 400);
  }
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
  assert.doesNotMatch(JSON.stringify(events), /raw provider diagnostics|Lanterns|fixture-provider-key/);
});

test("invalid provider envelopes, refusals and timeouts have distinct failure codes", async () => {
  const outcomes = [
    { status: 502, code: "invalid_output", send: async () => new Response("not JSON") },
    { status: 502, code: "invalid_output", send: async () => Response.json({
      status: "completed", output: [
        { type: "message", role: "assistant", content: [{ type: "refusal" }] },
      ],
    }) },
    { status: 504, code: "provider_timeout", send: async () => {
      throw new DOMException("provider details", "TimeoutError");
    } },
  ];
  for (const { status, code, send } of outcomes) {
    const handler = createSelectionInferenceHandler(new OpenAIInferenceApi(settings, send), deserializer);
    const response = await handler(request(selection));
    assert.equal(response.status, status);
    assert.deepEqual(await response.json(), { error: code });
  }
});
