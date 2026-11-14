import { apiClient } from "@/lib/api-client";
import { apiRoutes } from "@/lib/api-routes";
import type { AlertDetail, Ruleset } from "@/types/alerts";
import type { Alert, Page } from "@/types/api";
import type {
  AlertCategory,
  AlertPriority,
  AlertStatus,
  AlertType,
  EvidenceState,
  SourceDataset,
} from "@/types/clinical";

export interface ListAlertsParams {
  page?: number;
  page_size?: number;
  patient_id?: string;
  priority?: readonly AlertPriority[];
  alert_type?: readonly AlertType[];
  status?: readonly AlertStatus[];
  sort_order?: "asc" | "desc";
  category?: readonly AlertCategory[];
  source_dataset?: readonly SourceDataset[];
  icu_stay_id?: string;
  evidence_state?: readonly EvidenceState[];
}

export function listAlerts(
  params: ListAlertsParams = {},
  signal?: AbortSignal,
): Promise<Page<Alert>> {
  return apiClient.get<Page<Alert>>(apiRoutes.alerts(), {
    query: { ...params },
    signal,
    cache: "no-store",
  });
}

/** Alert detail: evidence, rule definition, allowed actions and audit history. */
export function getAlert(
  alertId: string,
  signal?: AbortSignal,
): Promise<AlertDetail> {
  return apiClient.get<AlertDetail>(apiRoutes.alert(alertId), {
    signal,
    cache: "no-store",
  });
}

export function acknowledgeAlert(
  alertId: string,
  note?: string,
): Promise<AlertDetail> {
  return apiClient.post<AlertDetail>(apiRoutes.alertAcknowledge(alertId), {
    note: note || null,
  });
}

export function resolveAlert(
  alertId: string,
  note?: string,
): Promise<AlertDetail> {
  return apiClient.post<AlertDetail>(apiRoutes.alertResolve(alertId), {
    note: note || null,
  });
}

export function getAlertRules(signal?: AbortSignal): Promise<Ruleset> {
  return apiClient.get<Ruleset>(apiRoutes.alertRules(), {
    signal,
    cache: "no-store",
  });
}
