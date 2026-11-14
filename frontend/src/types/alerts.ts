/** Mirrors backend `app/alert_engine/schemas.py` and `app/schemas/alert.py` (detail). */

import type { Alert } from "@/types/api";
import type {
  AlertCategory,
  AlertPriority,
  EvidenceState,
  MeasurementMethod,
  ObservationType,
} from "@/types/clinical";

export interface AlertEventRead {
  id: string;
  event_type: string;
  description: string;
  metadata: Record<string, unknown>;
  occurred_at: string;
}

export interface RuleInfo {
  rule_id: string;
  category: AlertCategory;
  title: string;
  description: string;
  condition: string;
  observation_type: ObservationType | null;
  applicable_methods: MeasurementMethod[];
  priority: string;
  explanation: string;
  source: string;
  source_note: string;
  limitations: string[];
  version: string;
}

/** One observation in persisted (live) evidence: absolute ISO times. */
export interface EvidenceObservation {
  id: string;
  observation_type: ObservationType;
  measurement_method: MeasurementMethod;
  value: number;
  unit: string;
  canonical_value: number | null;
  charted_at: string;
  recorded_at: string | null;
  received_at: string | null;
  available_at: string;
  source_dataset: string;
}

export interface EvidenceFinding {
  rule_id: string;
  dimension: string;
  severity: string;
  message: string;
}

export interface EvidenceSnapshot {
  evaluated_at?: string;
  condition?: string;
  observations?: EvidenceObservation[];
  quality_findings?: EvidenceFinding[];
  evidence_notes?: string[];
  other_methods_present?: string[];
}

export interface AlertDetail extends Alert {
  events: AlertEventRead[];
  evidence: {
    condition_onset?: string;
    raised_at?: string;
    onset?: EvidenceSnapshot;
    latest?: EvidenceSnapshot;
  };
  rule: RuleInfo | null;
  allowed_actions: ("acknowledge" | "resolve")[];
}

export interface Ruleset {
  version: string;
  experimental: boolean;
  disclaimer: string;
  rules: RuleInfo[];
}

/** Replay (reconstructed) alerts: elapsed seconds only, no lifecycle. */
export interface ReplayAlert {
  episode_id: string;
  rule_id: string;
  rule_version: string;
  category: AlertCategory;
  priority: AlertPriority;
  evidence_state: EvidenceState;
  title: string;
  summary: string;
  scope_observation_type: ObservationType | null;
  scope_measurement_method: MeasurementMethod | null;
  state: "ACTIVE" | "CLEARED";
  condition_onset_elapsed_seconds: number;
  raised_elapsed_seconds: number;
  cleared_elapsed_seconds: number | null;
  condition: string | null;
  observations: {
    id: string;
    observation_type: ObservationType;
    measurement_method: MeasurementMethod;
    value: number;
    unit: string;
    canonical_value: number | null;
    charted_elapsed_seconds: number;
    available_elapsed_seconds: number;
    source_dataset: string;
  }[];
  quality_findings: EvidenceFinding[];
  evidence_notes: string[];
}

export interface ReplayAlerts {
  evaluated_elapsed_seconds: number;
  ruleset_version: string;
  active: ReplayAlert[];
  recently_cleared: ReplayAlert[];
  counts: Record<string, number>;
  disclaimer: string;
}
