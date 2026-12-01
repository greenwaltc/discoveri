import assert from "node:assert/strict";
import { test } from "node:test";

import { createHandler, type Settings } from "./handler.ts";

const settings: Settings = {
  openAIKey: "fixture-provider-key",
  model: "fixture-model",
};
const song = {
  type: "song",
  mbid: "da110000-1111-4111-8111-000000000001",
  display_name: "Lanterns",
  subtype: "Recording",
  artist_credit: "Écho 夜",
};

function request(selection: unknown[]) {
  return new Request("https://example.invalid/functions/v1/selection-inference-v1", {
    method: "POST",
    headers: {
      apikey: "sb_publishable_fixture",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ selection }),
  });
}

test("accepts an anonymous selection and forwards only catalog fields to OpenAI", async () => {
  const handler = createHandler(settings, async (url, options) => {
    const headers = new Headers(options?.headers);
    assert.equal(url, "https://api.openai.com/v1/responses");
    assert.equal(headers.get("Authorization"), "Bearer fixture-provider-key");
    assert.equal(headers.has("apikey"), false);
    const body = JSON.parse(String(options?.body));
    assert.equal(body.model, "fixture-model");
    assert.equal(body.store, false);
    assert.equal(body.max_output_tokens, 600);
    assert.deepEqual(JSON.parse(body.input), { selection: [song] });
    return Response.json({
      status: "completed",
      output: [
        { type: "reasoning" },
        { type: "message", role: "assistant", content: [
          { type: "output_text", text: "Layered vocals." },
        ] },
      ],
    });
  });
  const response = await handler(request([{ ...song, extra: "unused" }]));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.deepEqual(await response.json(), { summary: "Layered vocals." });
});

test("disabled and invalid requests never call OpenAI", async () => {
  let calls = 0;
  const send: typeof fetch = async () => {
    calls++;
    return new Response(null, { status: 500 });
  };
  const handler = createHandler(settings, send);
  assert.equal((await createHandler(undefined, send)(request([song]))).status, 503);
  for (const selection of [[], [song, song], [{ ...song, mbid: "invalid" }]]) {
    assert.equal((await handler(request(selection))).status, 400);
  }
  assert.equal(calls, 0);
});

test("preflight succeeds and provider errors are sanitized", async () => {
  const handler = createHandler(settings, async () => {
    return new Response("raw provider diagnostics", { status: 429 });
  });
  const preflight = await handler(new Request("https://example.invalid", { method: "OPTIONS" }));
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Headers"), "apikey, content-type");
  const response = await handler(request([song]));
  assert.equal(response.status, 429);
  assert.deepEqual(await response.json(), { error: "provider_busy" });
});
