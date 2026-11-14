import { apiClient, ApiError } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { HealthResponse, ReadinessResponse } from "@/types/api";

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiClient.get<HealthResponse>(apiRoutes.health(), { signal, cache: "no-store" });
}

/** Readiness returns 503 with a valid body when a dependency is down. */
export async function getReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  try {
    return await apiClient.get<ReadinessResponse>(apiRoutes.healthReady(), { signal, cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 503 && isReadiness(error.details)) {
      return error.details;
    }
    throw error;
  }
}

function isReadiness(value: unknown): value is ReadinessResponse {
  return typeof value === "object" && value !== null && "status" in value && "checks" in value;
}
