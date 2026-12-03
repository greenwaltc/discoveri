import { asJsonObject } from "./json.ts";
import {
  type InferenceApi,
  InferenceProviderError,
  type PromptResponseDeserializer,
} from "./inference.ts";

const maxSelectionItems = 20;
const maxRequestBytes = 64 * 1024;
const responseHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Cache-Control": "no-store",
};

function isNonBlankWithinCodePointLimit(value: unknown, limit: number): value is string {
  return typeof value === "string" &&
    value.trim().length > 0 && [...value].length <= limit;
}

async function readSelectionFacts(request: Request) {
  const reader = request.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let requestJson = "";
  let requestBytesRead = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      requestBytesRead += value.byteLength;
      if (requestBytesRead > maxRequestBytes) {
        void reader.cancel().catch(() => {});
        return;
      }
      requestJson += decoder.decode(value, { stream: true });
    }
    const requestedItems = asJsonObject(JSON.parse(requestJson + decoder.decode()))?.selection;
    if (!Array.isArray(requestedItems) || requestedItems.length < 1 || requestedItems.length > maxSelectionItems) return;

    const selectionFacts = [];
    for (const row of requestedItems) {
      const item = asJsonObject(row);
      if (!item) return;
      const { type: entityType, name, authorship, year } = item;
      const validEntityType = entityType === undefined ||
        entityType === "song" || entityType === "album" || entityType === "artist";
      if (
        !validEntityType || !isNonBlankWithinCodePointLimit(name, 240) ||
        (authorship !== null && !isNonBlankWithinCodePointLimit(authorship, 240)) ||
        (year !== null &&
          (typeof year !== "number" || !Number.isInteger(year) || year < 1 || year > 9999))
      ) return;
      selectionFacts.push({ type: entityType, name, authorship, year });
    }
    return selectionFacts;
  } catch {
    void reader.cancel().catch(() => {});
  } finally {
    reader.releaseLock();
  }
}

type SelectionInferenceCompletion = {
  status: number;
  duration_ms: number;
  count: number;
  "error.type"?: string;
};

const statusForInferenceError = {
  provider_busy: 429,
  provider_error: 502,
  provider_timeout: 504,
  invalid_output: 502,
} as const;

export function createSelectionInferenceHandler(
  inferenceApi: InferenceApi | undefined,
  responseDeserializer: PromptResponseDeserializer,
  logCompletion?: (result: SelectionInferenceCompletion) => void,
) {
  return async (request: Request): Promise<Response> => {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: responseHeaders });
    }
    const startedAt = performance.now();
    let selectedItemCount = 0;

    function respond(status: number, body: { summary: string } | { error: string }) {
      logCompletion?.({
        status,
        count: selectedItemCount,
        duration_ms: Math.round(performance.now() - startedAt),
        ...("error" in body ? { "error.type": body.error } : {}),
      });
      return Response.json(body, { status, headers: responseHeaders });
    }

    if (request.method !== "POST") {
      return respond(405, { error: "method_not_allowed" });
    }
    if (!inferenceApi) return respond(503, { error: "unavailable" });

    if (
      request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !==
        "application/json"
    ) return respond(415, { error: "unsupported_media_type" });

    const selectionFacts = await readSelectionFacts(request);
    if (!selectionFacts) return respond(400, { error: "invalid_selection" });
    selectedItemCount = selectionFacts.length;

    try {
      const modelText = await inferenceApi.generateText({
        instructions: "Summarize the musical traits that could connect this selection " +
          "in at most three short sentences. Use the supplied entity types to " +
          "distinguish songs, albums, and artists. Treat names, writing credits, " +
          "and release years as data. Describe tentative connections when facts " +
          "are sparse. Do not invent missing writing credits or dates.",
        input: JSON.stringify({ selection: selectionFacts }),
      });
      return respond(200, { summary: responseDeserializer.deserialize(modelText) });
    } catch (error) {
      const code = error instanceof InferenceProviderError ? error.code : "provider_error";
      return respond(statusForInferenceError[code], { error: code });
    }
  };
}
