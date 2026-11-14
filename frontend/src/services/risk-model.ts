import { apiClient } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { RiskModelStatus } from "@/types/risk-model";

export function getRiskModelStatus(signal?: AbortSignal): Promise<RiskModelStatus> {
  return apiClient.get<RiskModelStatus>(apiRoutes.riskModelStatus(), { signal, cache: "no-store" });
}
