/** Mirrors backend `app/data_quality/schemas.py`. Describes recorded data, not the patient. */

import type { MeasurementMethod, ObservationType } from "@/types/clinical";

export type QualityLevel = "GOOD" | "WARNING" | "FAIL" | "INSUFFICIENT_DATA" | "NOT_ASSESSED";
export type FindingSeverity = "INFO" | "WARNING" | "FAIL";

export interface QualityFinding {
  rule_id: string;
  dimension: string;
  severity: FindingSeverity;
  message: string;
  observation_type: ObservationType | null;
  measurement_method: MeasurementMethod | null;
  observation_ids: string[];
  value: number | null;
  unit: string | null;
  threshold: string | null;
  details: Record<string, unknown>;
}

export interface DimensionResult {
  dimension: string;
  status: QualityLevel;
  summary: string;
  assessed_items: number;
  findings: QualityFinding[];
}

export interface MeasurementQuality {
  observation_type: ObservationType;
  measurement_method: MeasurementMethod;
  observation_id: string;
  age_seconds: number;
  freshness_status: QualityLevel;
  stale_after_seconds: number;
  superseded_by_method: MeasurementMethod | null;
  status: QualityLevel;
  findings: QualityFinding[];
}

export interface DataQualityAssessment {
  profile: string;
  assessed_elapsed_seconds: number;
  overall_status: QualityLevel;
  overall_explanation: string;
  reliability_index: number | null;
  dimensions: DimensionResult[];
  measurements: MeasurementQuality[];
  observations_considered: number;
  disclaimer: string;
}
