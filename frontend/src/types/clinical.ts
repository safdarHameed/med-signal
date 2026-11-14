/**
 * Clinical domain enumerations, mirroring the backend (`app/models/enums.py`).
 * Values are the exact strings used on the wire.
 */

/** Stored risk level. Labels are illustrative, not clinically validated. */
export type RiskLevel = "LOW" | "MODERATE" | "HIGH" | "UNKNOWN";

/** Dashboard reliability label derived by the backend from data-quality assessments. */
export type DataReliability = "RELIABLE" | "STALE" | "INCOMPLETE" | "UNVERIFIED" | "NOT_ASSESSED";

export type QualityStatus = "PASS" | "WARNING" | "FAIL" | "NOT_ASSESSED";

export type AlertType =
  | "URGENT_CLINICAL_REVIEW"
  /** Alert-engine clinical observation rule (software review prompt). */
  | "OBSERVATION_REVIEW"
  | "MEASUREMENT_VERIFICATION"
  | "OBSERVATION_UPDATE_REQUIRED"
  | "INFORMATIONAL";

export type AlertPriority = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";

export type AlertStatus = "NEW" | "ACKNOWLEDGED" | "RESOLVED" | "DISMISSED";

/** Alert-engine categories: never mixed or relabelled. */
export type AlertCategory = "CLINICAL_OBSERVATION" | "DATA_VERIFICATION";

export type EvidenceState =
  | "CLINICAL_CONCERN"
  | "MEASUREMENT_NEEDS_VERIFICATION"
  | "INSUFFICIENT_INFORMATION"
  | "DATA_PROBLEM";

export type ObservationType =
  | "HEART_RATE"
  | "RESPIRATORY_RATE"
  | "OXYGEN_SATURATION"
  | "SYSTOLIC_BLOOD_PRESSURE"
  | "DIASTOLIC_BLOOD_PRESSURE"
  | "MEAN_ARTERIAL_PRESSURE"
  | "TEMPERATURE";

export const ALERT_TYPES: readonly AlertType[] = [
  "URGENT_CLINICAL_REVIEW",
  "MEASUREMENT_VERIFICATION",
  "OBSERVATION_UPDATE_REQUIRED",
  "INFORMATIONAL",
];

/**
 * Record provenance. MIMIC_IV_DEMO is real de-identified data; SYNTHETIC_DEMO is fictional;
 * VIRTUAL_HOSPITAL is fictional data received from the local simulated FHIR server.
 */
export type SourceDataset = "SYNTHETIC_DEMO" | "MIMIC_IV_DEMO" | "VIRTUAL_HOSPITAL" | "UNSPECIFIED";

export type MeasurementMethod =
  | "NON_INVASIVE"
  | "ARTERIAL"
  | "MANUAL"
  | "VENTILATOR"
  | "OTHER"
  | "UNKNOWN";
