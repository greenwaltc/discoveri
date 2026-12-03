import { asJsonObject } from "./json.ts";
import {
  type InferenceApi,
  type PromptResponseDeserializer,
  InferenceProviderError,
} from "./inference.ts";

import { recommendationPrompt, type SelectionFact } from "./templates/recommendations.ts";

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

async function readRecommendationRequest(request: Request) {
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
    const body = asJsonObject(JSON.parse(requestJson + decoder.decode()));
    const requestedItems = body?.selection;
    const direction = body?.direction;
    if (direction != null && (typeof direction !== "string" || [...direction].length > 240)) return;
    if (!Array.isArray(requestedItems) || requestedItems.length < 1 || requestedItems.length > maxSelectionItems) return;

    const selectionFacts: SelectionFact[] = [];
    for (const row of requestedItems) {
      const item = asJsonObject(row);
      if (!item) return;
      const { type: entityType, name, year } = item;
      const validEntityType = entityType === undefined ||
        entityType === "song" || entityType === "album" || entityType === "artist";
      if (
        !validEntityType || !isNonBlankWithinCodePointLimit(name, 240) ||
        (year != null &&
          (typeof year !== "number" || !Number.isInteger(year) || year < 1 || year > 9999))
      ) return;
      const fact: SelectionFact = { name: name.trim(), type: entityType, year: year ?? undefined };
      for (const key of ["artist_credit", "authorship", "subtype"] as const) {
        const value = item[key];
        if (value == null) continue;
        if (typeof value !== "string" || [...value].length > 240) return;
        if (value.trim()) fact[key] = value.trim();
      }
      selectionFacts.push(fact);
    }
    return { selection: selectionFacts, direction: direction?.trim() || undefined };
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
  "error.detail"?: InferenceProviderError["detail"];
  "provider.http.status_code"?: number;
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

    function respond(
      status: number,
      body: { summary: string } | { error: string },
      providerError?: InferenceProviderError,
    ) {
      logCompletion?.({
        status,
        count: selectedItemCount,
        duration_ms: Math.round(performance.now() - startedAt),
        ...("error" in body ? { "error.type": body.error } : {}),
        "error.detail": providerError?.detail,
        "provider.http.status_code": providerError?.providerStatus,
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

    const input = await readRecommendationRequest(request);
    if (!input) return respond(400, { error: "invalid_selection" });
    selectedItemCount = input.selection.length;

    try {
      const modelText = await inferenceApi.generateText(recommendationPrompt(input.selection, input.direction));
      return respond(200, responseDeserializer.deserialize(modelText));
    } catch (error) {
      const providerError = error instanceof InferenceProviderError ? error : undefined;
      const code = providerError?.code ?? "provider_error";
      return respond(statusForInferenceError[code], { error: code }, providerError);
    }
  };
}
