/** Mirrors backend `app/virtual_hospital/schemas.py` and `app/integrations/fhir/status.py`. */

import type { ReplaySnapshot } from "@/types/replay";

export interface VirtualStay {
  stay_id: string;
  patient_id: string;
  /** Pseudonym, e.g. VH-BED-02 (fictional). */
  patient_display_identifier: string;
  stay_label: string;
  unit_name: string;
  is_active: boolean;
  elapsed_seconds: number;
  available_observation_count: number;
  seconds_since_last_observation: number | null;
}

/** Replay snapshot of a simulated stay as of now (or discharge). */
export interface LiveSnapshot extends ReplaySnapshot {
  as_of: string;
  is_active: boolean;
}

export type FhirSyncStatus = "RUNNING" | "SUCCEEDED" | "FAILED";
export type FhirReceiptOutcome =
  | "INGESTED"
  | "UPDATED"
  | "NOT_APPLIED"
  | "UNMAPPED"
  | "QUARANTINED"
  | "DEFERRED";

export interface FeedStatus {
  source_label: string;
  simulated: boolean;
  last_run: {
    status: FhirSyncStatus;
    started_at: string;
    finished_at: string | null;
    resources_received: number;
    outcome_counts: Record<string, number>;
    error: string | null;
  } | null;
  last_successful_sync_at: string | null;
  runs_total: number;
  runs_failed: number;
  resource_versions_by_outcome: Partial<Record<FhirReceiptOutcome, number>>;
  issues: {
    resource_type: string;
    outcome: FhirReceiptOutcome;
    reason: string;
    count: number;
  }[];
  patients: number;
  active_stays: number;
  completed_stays: number;
  observations: number;
  latest_observation_received_at: string | null;
}
