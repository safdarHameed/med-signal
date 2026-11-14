import { apiClient, invalidResponse } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type {
  AlertAnalytics,
  AnalyticsBundle,
  AnalyticsSource,
  AnalyticsWindow,
  DataOverview,
  EvaluationSummary,
  QualityAnalytics,
  SourceInventory,
} from "@/types/analytics";

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/**
 * The first MIMIC replay analysis after a data change runs the alert and data-quality
 * engines over every stay (about 30 s); later requests are served from a cache.
 */
const ANALYTICS_TIMEOUT_MS = 120_000;

/** Every analytics response carries its scope; a drifted contract fails loudly. */
function assertScoped(value: unknown, what: string, keys: readonly string[]): void {
  const ok =
    isRecord(value) &&
    isRecord(value.scope) &&
    typeof value.scope.source === "string" &&
    typeof value.scope.exposure_stay_days === "number" &&
    keys.every((k) => k in value);
  if (!ok) throw invalidResponse(`analytics ${what}`);
}

async function get<T>(
  path: string,
  what: string,
  keys: readonly string[],
  source: AnalyticsSource,
  window: AnalyticsWindow,
  asOf: string,
  signal?: AbortSignal,
): Promise<T> {
  const data = await apiClient.get<unknown>(path, {
    signal,
    cache: "no-store",
    query: { source, window, as_of: asOf },
    timeoutMs: ANALYTICS_TIMEOUT_MS,
  });
  assertScoped(data, what, keys);
  return data as T;
}

export function getAnalyticsSources(signal?: AbortSignal): Promise<SourceInventory> {
  return apiClient.get<SourceInventory>(apiRoutes.analyticsSources(), {
    signal,
    cache: "no-store",
  });
}

/**
 * All four sections for one source and window, fetched in parallel with one shared
 * `asOf` (server time), so every card, chart and breakdown uses the same time boundary.
 */
export async function getAnalytics(
  source: AnalyticsSource,
  window: AnalyticsWindow,
  asOf: string,
  signal?: AbortSignal,
): Promise<AnalyticsBundle> {
  const [overview, quality, alerts, evaluation] = await Promise.all([
    get<DataOverview>(apiRoutes.analyticsOverview(), "overview", ["observations", "volume", "by_type"], source, window, asOf, signal),
    get<QualityAnalytics>(apiRoutes.analyticsQuality(), "data quality", ["checkpoints", "overall", "dimensions"], source, window, asOf, signal),
    get<AlertAnalytics>(apiRoutes.analyticsAlerts(), "alerts", ["total", "by_category", "trend", "lifecycle"], source, window, asOf, signal),
    get<EvaluationSummary>(apiRoutes.analyticsEvaluation(), "evaluation", ["statements", "not_measured"], source, window, asOf, signal),
  ]);
  return { overview, quality, alerts, evaluation };
}
