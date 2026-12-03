import { createSelectionInferenceHandler } from "./handler.ts";
import { PassthroughPromptResponseDeserializer } from "./inference.ts";
import { OpenAIInferenceApi } from "./openai_inference_api.ts";

const openAIApiKey = Deno.env.get("OPENAI_API_KEY")?.trim();
const openAIModel = Deno.env.get("OPENAI_INFERENCE_MODEL")?.trim();
const deploymentEnvironment = Deno.env.get("DEPLOYMENT_ENVIRONMENT")?.trim() || "development";
const inferenceApi = openAIApiKey && openAIModel ? new OpenAIInferenceApi({ apiKey: openAIApiKey, model: openAIModel }) : undefined;

Deno.serve(createSelectionInferenceHandler(inferenceApi, new PassthroughPromptResponseDeserializer(), (attributes) => {
  const succeeded = attributes.status < 400;
  console.log(JSON.stringify({
    timestamp: new Date().toISOString(),
    severity: succeeded ? "INFO" : "ERROR",
    event_name: "inference.request.completed",
    message: succeeded ? "Selection inference completed" : "Selection inference failed",
    resource: {
      "service.name": "selection-inference-v1",
      "deployment.environment.name": deploymentEnvironment,
    },
    attributes: { outcome: succeeded ? "success" : "failure", ...attributes },
  }));
}));
