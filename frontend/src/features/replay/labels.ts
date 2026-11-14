import type { MeasurementMethod, ObservationType, SourceDataset } from "@/types/clinical";

export const OBSERVATION_LABEL: Record<ObservationType, { label: string; short: string }> = {
  HEART_RATE: { label: "Heart rate", short: "HR" },
  RESPIRATORY_RATE: { label: "Respiratory rate", short: "RR" },
  OXYGEN_SATURATION: { label: "SpO₂", short: "SpO₂" },
  SYSTOLIC_BLOOD_PRESSURE: { label: "Systolic BP", short: "SBP" },
  DIASTOLIC_BLOOD_PRESSURE: { label: "Diastolic BP", short: "DBP" },
  MEAN_ARTERIAL_PRESSURE: { label: "Mean arterial pressure", short: "MAP" },
  TEMPERATURE: { label: "Temperature", short: "Temp" },
};

export const OBSERVATION_ORDER: ObservationType[] = [
  "HEART_RATE",
  "RESPIRATORY_RATE",
  "OXYGEN_SATURATION",
  "SYSTOLIC_BLOOD_PRESSURE",
  "DIASTOLIC_BLOOD_PRESSURE",
  "MEAN_ARTERIAL_PRESSURE",
  "TEMPERATURE",
];

export const METHOD_LABEL: Record<MeasurementMethod, string> = {
  NON_INVASIVE: "Non-invasive",
  ARTERIAL: "Arterial line",
  MANUAL: "Manual",
  VENTILATOR: "Ventilator",
  OTHER: "Pulse oximetry / other",
  UNKNOWN: "Method not stated",
};

export const SOURCE_LABEL: Record<SourceDataset, string> = {
  MIMIC_IV_DEMO: "MIMIC-IV Demo (de-identified)",
  SYNTHETIC_DEMO: "Synthetic demo",
  VIRTUAL_HOSPITAL: "Virtual Hospital (simulated FHIR feed)",
  UNSPECIFIED: "Unspecified source",
};
