import type { FhirReceiptOutcome } from "@/types/virtual-hospital";

/** Plain-language explanation of why a received FHIR resource was not stored as-is. */
export const REASON_LABEL: Record<string, string> = {
  unmapped_code:
    "Code has no safe mapping (kept in the ledger, not shown as a vital sign)",
  unmapped_component_code: "Panel component code has no safe mapping",
  unsupported_unit: "Unit is not an accepted UCUM unit for this measurement",
  unsupported_value_type: "Value is not a quantity",
  later_version_not_applied:
    "Later version (correction) recorded but not applied",
  data_absent: "Measurement reported as absent",
  status_preliminary: "Preliminary result (waiting for a final version)",
  "status_entered-in-error": "Entered in error",
  missing_timezone: "Timestamp without a timezone",
  imprecise_or_invalid_timestamp: "Timestamp is imprecise or invalid",
  missing_effective_time: "No measurement time",
  effective_time_in_future: "Measurement time is in the future",
  not_tagged_as_synthetic_test_data:
    "Not tagged as synthetic test data (refused)",
  patient_not_received: "Waiting for the patient record",
  encounter_not_received: "Waiting for the encounter record",
  subject_encounter_mismatch: "Patient and encounter do not match",
  admission_time_changed:
    "Admission time changed after first receipt (not applied)",
};

export const OUTCOME_LABEL: Record<FhirReceiptOutcome, string> = {
  INGESTED: "Stored",
  UPDATED: "Updated",
  NOT_APPLIED: "Not applied",
  UNMAPPED: "Unmapped",
  QUARANTINED: "Quarantined",
  DEFERRED: "Deferred",
};
