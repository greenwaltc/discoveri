import { recommendationResponseFormat } from "./templates/recommendations.ts";
import { asJsonObject } from "./json.ts";
import {
  type InferenceApi,
  InferenceProviderError,
  type InferencePrompt,
} from "./inference.ts";

const maxAssistantTextCodeUnits = 16_000;
const openAIRequestTimeoutMs = 20_000;
const reasoningEfforts = ["none", "minimal", "low", "medium", "high", "xhigh", "max"] as const;

type OpenAIReasoningEffort = typeof reasoningEfforts[number];

type OpenAIInferenceConfig = Readonly<{
  apiKey: string;
  model: string;
  reasoningEffort: OpenAIReasoningEffort;
}>;

export function parseOpenAIReasoningEffort(
  configuredValue: string | undefined,
): OpenAIReasoningEffort | undefined {
  const requestedEffort = configuredValue?.trim() || "none";
  return reasoningEfforts.find((effort) => effort === requestedEffort);
}

export class OpenAIInferenceApi implements InferenceApi {
  private readonly config: OpenAIInferenceConfig;
  private readonly fetchResponse: typeof fetch;

  constructor(config: OpenAIInferenceConfig, fetchResponse: typeof fetch = fetch) {
    this.config = config;
    this.fetchResponse = fetchResponse;
  }

  async generateText(prompt: InferencePrompt): Promise<string> {
    try {
      const response = await this.fetchResponse("https://api.openai.com/v1/responses", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${this.config.apiKey}`,
          "Content-Type": "application/json",
        },
        redirect: "error",
        signal: AbortSignal.timeout(openAIRequestTimeoutMs),
        body: JSON.stringify({
          model: this.config.model,
          store: false,
          max_output_tokens: 8_192,
          text: { format: recommendationResponseFormat },
          ...prompt,
          reasoning: { effort: this.config.reasoningEffort },
        }),
      });
      if (!response.ok) {
        throw new InferenceProviderError(
          response.status === 429 ? "provider_busy" : "provider_error",
          undefined,
          response.status,
        );
      }
      return readAssistantText(await response.json());
    } catch (error) {
      if (error instanceof InferenceProviderError) throw error;
      if (error instanceof SyntaxError) {
        throw new InferenceProviderError("invalid_output", "invalid_response_envelope");
      }
      throw new InferenceProviderError(
        error instanceof Error && error.name === "TimeoutError"
          ? "provider_timeout"
          : "provider_error",
      );
    }
  }
}

function readAssistantText(payload: unknown): string {
  const result = asJsonObject(payload);
  if (result?.status === "incomplete") {
    const reason = asJsonObject(result.incomplete_details)?.reason;
    throw new InferenceProviderError(
      "invalid_output",
      reason === "max_output_tokens" ? "output_token_limit" : "incomplete_response",
    );
  }
  if (result?.status !== "completed" || !Array.isArray(result.output)) {
    throw new InferenceProviderError("invalid_output", "invalid_response_envelope");
  }
  const textParts: string[] = [];
  for (const item of result.output) {
    const message = asJsonObject(item);
    if (
      message?.type !== "message" || message.role !== "assistant" ||
      !Array.isArray(message.content)
    ) continue;
    for (const value of message.content) {
      const part = asJsonObject(value);
      if (part?.type === "refusal") {
        throw new InferenceProviderError("invalid_output", "model_refusal");
      }
      if (part?.type === "output_text" && typeof part.text === "string") {
        textParts.push(part.text);
      }
    }
  }
  const assistantText = textParts.join("");
  if (assistantText.trim().length === 0 || assistantText.length > maxAssistantTextCodeUnits) {
    throw new InferenceProviderError("invalid_output", "invalid_response_envelope");
  }
  return assistantText;
}
