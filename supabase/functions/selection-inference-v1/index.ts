import { deserializeRecommendations } from "./recommendation_response.ts";
import { createSelectionInferenceHandler } from "./handler.ts";
import { OpenAIInferenceApi, parseOpenAIReasoningEffort } from "./openai_inference_api.ts";

const openAIApiKey = Deno.env.get("OPENAI_API_KEY")?.trim();
const openAIModel = Deno.env.get("OPENAI_INFERENCE_MODEL")?.trim();
const reasoningEffort = parseOpenAIReasoningEffort(Deno.env.get("OPENAI_REASONING_EFFORT"));
const deploymentEnvironment = Deno.env.get("DEPLOYMENT_ENVIRONMENT")?.trim() || "development";
const inferenceApi = openAIApiKey && openAIModel && reasoningEffort
  ? new OpenAIInferenceApi({ apiKey: openAIApiKey, model: openAIModel, reasoningEffort })
  : undefined;

function logInferenceEvent(
  severity: "INFO" | "ERROR",
  eventName: string,
  message: string,
  attributes: Record<string, unknown>,
): void {
  console.log(JSON.stringify({
    timestamp: new Date().toISOString(),
    severity,
    event_name: eventName,
    message,
    resource: {
      "service.name": "selection-inference-v1",
      "deployment.environment.name": deploymentEnvironment,
    },
    attributes,
  }));
}

if (!reasoningEffort) {
  logInferenceEvent(
    "ERROR",
    "inference.configuration.invalid",
    "OPENAI_REASONING_EFFORT must be a supported Responses API effort",
    { "error.type": "invalid_reasoning_effort" },
  );
}

Deno.serve(createSelectionInferenceHandler(
  inferenceApi,
  { deserialize: deserializeRecommendations },
  (attributes) => {
    const succeeded = attributes.status < 400;
    logInferenceEvent(
      succeeded ? "INFO" : "ERROR",
      "inference.request.completed",
      succeeded ? "Selection inference completed" : "Selection inference failed",
      { outcome: succeeded ? "success" : "failure", ...attributes },
    );
  },
));
