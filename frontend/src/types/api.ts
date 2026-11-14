/** Types mirroring backend Pydantic schemas (app/schemas). */

import type {
  AlertCategory,
  AlertPriority,
  AlertStatus,
  AlertType,
  EvidenceState,
  RiskLevel,
  SourceDataset,
} from "@/types/clinical";

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string | null;
}

export interface ApiErrorResponse {
  error: ApiErrorBody;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export type ComponentStatus = "ok" | "unavailable";

export interface ComponentCheck {
  status: ComponentStatus;
  latency_ms: number | null;
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: Record<string, ComponentCheck>;
  timestamp: string;
}

// --- Pagination & resources (mirrors backend app/schemas/common.py, clinical.py, alert.py) ---

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface IcuStay {
  id: string;
  patient_id: string;
  admission_identifier: string;
  unit_name: string;
  admission_time: string;
  discharge_time: string | null;
  is_active: boolean;
}

export interface RiskSummary {
  id: string;
  risk_level: RiskLevel;
  risk_score: number | null;
  assessment_time: string;
}

export interface PatientListItem {
  id: string;
  patient_identifier: string;
  display_identifier: string;
  source_dataset: SourceDataset;
  created_at: string;
  updated_at: string;
  latest_stay: IcuStay | null;
  latest_risk: RiskSummary | null;
}

export interface PatientDetail extends Omit<PatientListItem, "latest_risk"> {
  stays: IcuStay[];
}

export interface Alert {
  id: string;
  patient_id: string;
  patient_display_identifier: string;
  icu_stay_id: string | null;
  alert_type: AlertType;
  priority: AlertPriority;
  status: AlertStatus;
  title: string;
  description: string;
  explanation: string | null;
  risk_assessment_id: string | null;
  data_quality_assessment_id: string | null;
  triggered_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
  // Alert engine (Phase 11); null/defaults for legacy seeded alerts.
  category: AlertCategory | null;
  source_dataset: SourceDataset;
  /** True for Virtual Hospital (simulated) alerts. */
  simulated: boolean;
  rule_id: string | null;
  rule_version: string | null;
  evidence_state: EvidenceState | null;
  condition_last_met_at: string | null;
  condition_cleared_at: string | null;
}
