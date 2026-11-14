/** Mirrors backend `app/replay/schemas.py`. All times are elapsed seconds since ICU admission. */

import type { MeasurementMethod, ObservationType, SourceDataset } from "@/types/clinical";
import type { ReplayAlerts } from "@/types/alerts";
import type { DataQualityAssessment } from "@/types/data-quality";

export type StayPosition = "BEFORE_ADMISSION" | "WITHIN_STAY" | "AFTER_DISCHARGE";

export interface ReplayStaySummary {
  stay_id: string;
  patient_id: string;
  patient_display_identifier: string;
  stay_label: string;
  unit_name: string;
  source_dataset: SourceDataset;
  duration_seconds: number;
  observation_count: number;
  treatment_segment_count: number;
}

export interface ReplayMetadata extends ReplayStaySummary {
  series: { observation_type: ObservationType; measurement_method: MeasurementMethod; count: number }[];
  medications: string[];
  out_of_stay: {
    observations_charted_before_admission: number;
    observations_charted_after_discharge: number;
    observations_available_after_discharge: number;
    treatments_started_before_admission: number;
    treatments_available_after_discharge: number;
  };
  bucket_seconds: number;
  availability_density: { start_seconds: number; observations: number; treatment_segments: number }[];
}

export interface ReplayObservation {
  id: string;
  observation_type: ObservationType;
  measurement_method: MeasurementMethod;
  value: number;
  unit: string;
  normalized_value: number | null;
  normalized_unit: string | null;
  charted_elapsed_seconds: number;
  recorded_elapsed_seconds: number | null;
  available_elapsed_seconds: number;
  stay_position: StayPosition;
  source_dataset: SourceDataset;
  source_item_identifier: string | null;
}

export interface LatestValue {
  observation_type: ObservationType;
  measurement_method: MeasurementMethod;
  observation: ReplayObservation;
  age_seconds: number;
}

export interface ReplayTreatmentSegment {
  id: string;
  medication_name: string;
  order_group: number;
  rate: number | null;
  rate_unit: string | null;
  amount: number | null;
  amount_unit: string | null;
  start_elapsed_seconds: number;
  end_elapsed_seconds: number | null;
  ongoing: boolean;
  status: string | null;
  administration_category: string | null;
  available_elapsed_seconds: number;
  stay_position: StayPosition;
  source_item_identifier: string;
}

export interface ReplaySnapshot {
  stay: ReplayStaySummary;
  elapsed_seconds: number;
  is_end: boolean;
  available_observation_count: number;
  available_treatment_segment_count: number;
  latest: LatestValue[];
  since_seconds: number | null;
  new_observations: ReplayObservation[];
  new_observation_count: number;
  new_observations_truncated: boolean;
  treatments: {
    active: ReplayTreatmentSegment[];
    segments: ReplayTreatmentSegment[];
    segments_truncated: boolean;
  };
  /** Assessment of the recorded data at this replay time (not a clinical risk). */
  data_quality: DataQualityAssessment;
  /** Alerts reconstructed from data available at this time (experimental rules). */
  alerts: ReplayAlerts;
}
