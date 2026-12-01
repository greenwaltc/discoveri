import { createHandler } from "./handler.ts";

const openAIKey = Deno.env.get("OPENAI_API_KEY")?.trim();
const model = Deno.env.get("OPENAI_INFERENCE_MODEL")?.trim();

Deno.serve(createHandler(openAIKey && model ? { openAIKey, model } : undefined));
