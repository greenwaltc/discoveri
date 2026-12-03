export type InferencePrompt = Readonly<{ instructions: string; input: string }>;

export interface InferenceApi {
  generateText(prompt: InferencePrompt): Promise<string>;
}

export type InferenceProviderErrorCode =
  | "provider_busy"
  | "provider_error"
  | "provider_timeout"
  | "invalid_output";

export class InferenceProviderError extends Error {
  readonly code: InferenceProviderErrorCode;

  constructor(code: InferenceProviderErrorCode) {
    super(code);
    this.code = code;
  }
}

export interface PromptResponseDeserializer {
  deserialize(response: string): string;
}

export class PassthroughPromptResponseDeserializer
  implements PromptResponseDeserializer {
  deserialize(response: string): string {
    return response;
  }
}
