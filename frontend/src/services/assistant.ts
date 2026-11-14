import { apiClient, invalidResponse } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { AskRequest, AssistantAnswer, AssistantStatus } from "@/types/assistant";

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** Provider availability and privacy policy (no credentials are ever returned). */
export function getAssistantStatus(signal?: AbortSignal): Promise<AssistantStatus> {
  return apiClient.get<AssistantStatus>(apiRoutes.assistantStatus(), {
    signal,
    cache: "no-store",
  });
}

/** One question. Generous timeout: the backend itself bounds the provider call. */
export async function askAssistant(
  body: AskRequest,
  signal?: AbortSignal,
): Promise<AssistantAnswer> {
  const data = await apiClient.post<unknown>(apiRoutes.assistantAsk(), body, {
    signal,
    timeoutMs: 150_000,
  });
  if (
    !isRecord(data) ||
    typeof data.session_id !== "string" ||
    typeof data.status !== "string" ||
    !Array.isArray(data.evidence)
  ) {
    throw invalidResponse("assistant");
  }
  return data as unknown as AssistantAnswer;
}

export function clearAssistantSession(sessionId: string): Promise<void> {
  return apiClient.delete<void>(apiRoutes.assistantSession(sessionId));
}
