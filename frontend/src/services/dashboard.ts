import { apiClient, invalidResponse } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { DashboardOverview } from "@/types/dashboard";

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const hasNumbers = (v: unknown, keys: readonly string[]): boolean =>
  isRecord(v) && keys.every((k) => typeof v[k] === "number");

/**
 * Lightweight structural validation of the overview contract (no extra dependency).
 * Checks the fields every widget relies on so a contract drift fails loudly
 * instead of rendering misleading numbers.
 */
export function assertDashboardOverview(value: unknown): asserts value is DashboardOverview {
  const ok =
    isRecord(value) &&
    typeof value.generated_at === "string" &&
    Array.isArray(value.data_sources) &&
    hasNumbers(value.metrics, [
      "monitored_patients",
      "elevated_risk",
      "alerts_requiring_review",
      "data_verification_needed",
    ]) &&
    hasNumbers(value.risk_distribution, ["low", "moderate", "high", "unknown", "not_assessed"]) &&
    Array.isArray(value.patients) &&
    value.patients.every(
      (p) => isRecord(p) && typeof p.display_identifier === "string" && isRecord(p.vitals),
    ) &&
    Array.isArray(value.recent_alerts) &&
    Array.isArray(value.alert_trends) &&
    value.alert_trends.every((t) => isRecord(t) && typeof t.day === "string" && isRecord(t.by_type));
  if (!ok) throw invalidResponse("dashboard overview");
}

export async function getDashboardOverview(signal?: AbortSignal): Promise<DashboardOverview> {
  const data = await apiClient.get<unknown>(apiRoutes.dashboardOverview(), {
    signal,
    cache: "no-store",
  });
  assertDashboardOverview(data);
  return data;
}
