/** Contract of /api/v1/analytics/* (aggregates only; no identifiers). */
import type {
  AlertCategory,
  ObservationType,
  SourceDataset,
} from "@/types/clinical";
import type { FindingSeverity, QualityLevel } from "@/types/data-quality";

export type AnalyticsSource = "MIMIC_IV_DEMO" | "VIRTUAL_HOSPITAL";
export type AnalyticsWindow = "1h" | "6h" | "24h" | "72h" | "7d" | "full";

export interface ScopeInfo {
  source: AnalyticsSource;
  source_label: string;
  simulated: boolean;
  window: AnalyticsWindow;
  mode: "REPLAY_HORIZON" | "LIVE_WINDOW";
  description: string;
  horizon_hours: number | null;
  window_start: string | null;
  window_end: string | null;
  stays_included: number;
  exposure_stay_days: number;
  as_of: string;
  generated_at: string;
  replay_analysis_computed_at: string | null;
}

export interface Unavailable {
  metric: string;
  reason: string;
}

export interface CountItem {
  key: string;
  label: string;
  count: number;
  share: number | null;
}

export interface Distribution {
  total: number;
  items: CountItem[];
}

export interface VolumeBucket {
  index: number;
  label: string;
  start_offset_seconds: number;
  open_ended: boolean;
  by_availability: number;
  by_charted_time: number;
  exposure_stay_hours: number;
}

export interface DataOverview {
  scope: ScopeInfo;
  patients: number;
  stays: number;
  stays_with_observations: number;
  observations: number;
  excluded_available_after_cutoff: number;
  observations_per_stay_day: number | null;
  by_type: Distribution;
  by_method: Distribution;
  by_source_feed: Distribution;
  volume: VolumeBucket[];
  bucket_minutes: number;
  charted_before_origin: number;
  notes: string[];
}

export interface StatusCount {
  status: QualityLevel;
  count: number;
  share: number | null;
}

export interface FindingCount {
  rule_id: string;
  label: string;
  dimension: string;
  severity: FindingSeverity;
  checkpoints: number;
  share_of_checkpoints: number | null;
}

export interface DimensionBreakdown {
  dimension: string;
  label: string;
  description: string;
  statuses: StatusCount[];
  checkpoints_flagged: number;
  findings: FindingCount[];
}

export interface FlaggedCategory {
  observation_type: ObservationType;
  rule_id: string;
  label: string;
  dimension: string;
  severity: FindingSeverity;
  checkpoints: number;
}

export interface AgeStats {
  observation_type: ObservationType;
  checkpoints_with_value: number;
  median_minutes: number | null;
  p90_minutes: number | null;
}

export interface DelayStats {
  observations: number;
  median_minutes: number | null;
  p90_minutes: number | null;
  max_minutes: number | null;
}

export interface QualityAnalytics {
  scope: ScopeInfo;
  checkpoint_interval_minutes: number;
  checkpoints: number;
  overall: StatusCount[];
  dimensions: DimensionBreakdown[];
  top_flagged: FlaggedCategory[];
  measurement_age: AgeStats[];
  timing: {
    availability_delay: DelayStats;
    recording_delay: DelayStats;
    receipt_delay: DelayStats | null;
    availability_inferred: number;
    recorded_before_charted: number;
  };
  screening: { screened: number; flagged: number; by_rule: CountItem[]; by_type: CountItem[] };
  not_reported: Unavailable[];
  notes: string[];
}

export interface RuleCount {
  rule_id: string;
  title: string;
  category: AlertCategory;
  count: number;
  per_stay_day: number | null;
}

export interface AlertTrendBucket {
  index: number;
  label: string;
  start_offset_seconds: number;
  open_ended: boolean;
  clinical: number;
  verification: number;
  exposure_stay_hours: number;
}

export interface DurationStats {
  count: number;
  median_minutes: number | null;
  p90_minutes: number | null;
}

export interface Lifecycle {
  available: boolean;
  explanation: string;
  statuses: CountItem[];
  acknowledged: number | null;
  resolved: number | null;
  time_to_acknowledge: DurationStats | null;
  time_to_resolve: DurationStats | null;
}

export interface AlertAnalytics {
  scope: ScopeInfo;
  basis: "RECONSTRUCTED_REPLAY" | "PERSISTED_LIVE";
  basis_explanation: string;
  ruleset_version: string;
  total: number;
  per_stay_day: number | null;
  by_category: Distribution;
  by_priority: Distribution;
  by_category_priority: CountItem[];
  by_evidence_state: Distribution;
  by_rule: RuleCount[];
  condition_state: Distribution;
  condition_duration: DurationStats;
  stays_with_alerts: number;
  stays_with_clinical_alerts: number;
  stays_with_verification_alerts: number;
  recurrences: number;
  stays_with_recurrence: number;
  suppressed_transient: number | null;
  trend: AlertTrendBucket[];
  bucket_minutes: number;
  lifecycle: Lifecycle;
  notes: string[];
}

export interface Statement {
  id: string;
  kind: "OBSERVATION" | "LIMITATION";
  text: string;
  basis: string[];
}

export interface EvaluationSummary {
  scope: ScopeInfo;
  statements: Statement[];
  not_measured: Unavailable[];
  risk_model: {
    available: boolean;
    message: string;
    feasibility: { independent_events: number; required_events: number; gate_passed: boolean };
    documentation: string;
  };
  disclaimer: string;
}

export interface SourceInventoryItem {
  source: SourceDataset;
  label: string;
  description: string;
  simulated: boolean;
  analysed: boolean;
  patients: number;
  stays: number;
  completed_stays: number;
  active_stays: number;
  observations: number;
  windows: AnalyticsWindow[];
  default_window: AnalyticsWindow | null;
  precomputed: boolean | null;
}

export interface SourceInventory {
  generated_at: string;
  sources: SourceInventoryItem[];
  disclaimer: string;
}

export interface AnalyticsBundle {
  overview: DataOverview;
  quality: QualityAnalytics;
  alerts: AlertAnalytics;
  evaluation: EvaluationSummary;
}
