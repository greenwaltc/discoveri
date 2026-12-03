import { InferenceProviderError } from "./inference.ts";
import { asJsonObject } from "./json.ts";
import { matchStrengths, maxRecommendations, maxNameLength, maxArtistLength, maxReasonLength } from "./templates/recommendations.ts";

function boundedText(value: unknown, limit: number): value is string {
  return typeof value === "string" && value.trim().length > 0 && value.length <= limit;
}

export function deserializeRecommendations(text: string) {
  let payload;
  try {
    payload = asJsonObject(JSON.parse(text));
  } catch {
    throw new InferenceProviderError("invalid_output", "invalid_recommendations");
  }
  const rows = payload?.recommendations;
  if (!Array.isArray(rows) || rows.length > maxRecommendations) {
    throw new InferenceProviderError("invalid_output", "invalid_recommendations");
  }
  const recommendations = rows.map((row: unknown) => {
    const { type, name, artist, match, reason } = asJsonObject(row) ?? {};
    if ((type !== "artist" && type !== "album" && type !== "song") ||
      !matchStrengths.some((strength) => strength === match) ||
      !boundedText(name, maxNameLength) || !boundedText(reason, maxReasonLength)) {
      throw new InferenceProviderError("invalid_output", "invalid_recommendations");
    }
    const item = { type, name: name.trim(), match, reason: reason.trim() };
    if (type === "artist") return item;
    if (!boundedText(artist, maxArtistLength)) throw new InferenceProviderError("invalid_output", "invalid_recommendations");
    return { ...item, artist: artist.trim() };
  });
  // Existing v1 clients display the summary and enforce a 4,000-unit limit.
  const summary = recommendations.map((item, index) => {
    const label = "artist" in item ? `${item.name} — ${item.artist}` : item.name;
    const strength = item.match === "strong" ? "Strong match" : "Partial match";
    return `${index + 1}. ${label} (${item.type}) · ${strength}\n${item.reason}`;
  }).join("\n\n") || "No recommendations matched this selection.";
  return { recommendations, summary };
}
