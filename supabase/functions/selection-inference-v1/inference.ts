export type InferencePrompt = Readonly<{ instructions: string; input: string }>;

export interface InferenceApi {
  generateText(prompt: InferencePrompt): Promise<string>;
}

export type InferenceProviderErrorCode =
  | "provider_busy"
  | "provider_error"
  | "provider_timeout"
  | "invalid_output";

type InferenceFailureDetail =
  | "output_token_limit"
  | "incomplete_response"
  | "invalid_response_envelope"
  | "model_refusal"
  | "invalid_recommendations";

export class InferenceProviderError extends Error {
  readonly code: InferenceProviderErrorCode;
  readonly detail?: InferenceFailureDetail;
  readonly providerStatus?: number;

  constructor(
    code: InferenceProviderErrorCode,
    detail?: InferenceFailureDetail,
    providerStatus?: number,
  ) {
    super(code);
    this.code = code;
    this.detail = detail;
    this.providerStatus = providerStatus;
  }
}

export interface PromptResponseDeserializer {
  deserialize(response: string): { summary: string; recommendations: readonly unknown[] };
}
