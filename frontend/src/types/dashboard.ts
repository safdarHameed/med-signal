/** Mirrors backend `app/schemas/dashboard.py` (GET /api/v1/dashboard/overview). */

import type {
  AlertPriority,
  AlertStatus,
  AlertType,
  DataReliability,
  RiskLevel,
} from "@/types/clinical";

export interface DashboardMetrics {
  monitored_patients: number;
  elevated_risk: number;
  alerts_requiring_review: number;
  data_verification_needed: number;
}

/** Monitored patients by latest risk level; buckets sum to monitored_patients. */
export interface RiskDistribution {
  low: number;
  moderate: number;
  high: number;
  unknown: number;
  not_assessed: number;
}

export interface VitalReading {
  value: number;
  unit: string;
  charted_at: string;
}

export interface PatientVitals {
  heart_rate: VitalReading | null;
  oxygen_saturation: VitalReading | null;
  systolic_blood_pressure: VitalReading | null;
  diastolic_blood_pressure: VitalReading | null;
}

export interface MonitoredPatientRow {
  patient_id: string;
  display_identifier: string;
  icu_stay_id: string;
  unit_name: string;
  risk_level: RiskLevel | null;
  risk_assessed_at: string | null;
  vitals: PatientVitals;
  data_reliability: DataReliability;
  data_quality_assessed_at: string | null;
  last_updated_at: string | null;
}

export interface DashboardAlert {
  id: string;
  patient_id: string;
  patient_display_identifier: string;
  alert_type: AlertType;
  priority: AlertPriority;
  status: AlertStatus;
  title: string;
  description: string;
  triggered_at: string;
}

export interface AlertTrendPoint {
  /** UTC calendar day, YYYY-MM-DD. */
  day: string;
  total: number;
  by_type: Record<AlertType, number>;
}

export interface DashboardOverview {
  environment: string;
  generated_at: string;
  data_sources: string[];
  metrics: DashboardMetrics;
  risk_distribution: RiskDistribution;
  patients: MonitoredPatientRow[];
  recent_alerts: DashboardAlert[];
  alert_trends: AlertTrendPoint[];
  alert_trend_days: number;
}
