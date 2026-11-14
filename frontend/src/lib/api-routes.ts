/**
 * Every backend path in one place (relative to NEXT_PUBLIC_API_BASE_URL, i.e. /api/v1).
 * Services build requests from these helpers; no component hard-codes a URL.
 */
const id = (value: string) => encodeURIComponent(value);

export const apiRoutes = {
  health: () => "/health",
  healthReady: () => "/health/ready",
  dashboardOverview: () => "/dashboard/overview",
  patients: () => "/patients",
  patient: (patientId: string) => `/patients/${id(patientId)}`,
  patientStays: (patientId: string) => `/patients/${id(patientId)}/stays`,
  patientLatestObservations: (patientId: string) =>
    `/patients/${id(patientId)}/observations/latest`,
  patientLatestDataQuality: (patientId: string) =>
    `/patients/${id(patientId)}/data-quality/latest`,
  patientLatestRisk: (patientId: string) => `/patients/${id(patientId)}/risk/latest`,
  stay: (stayId: string) => `/stays/${id(stayId)}`,
  stayObservations: (stayId: string) => `/stays/${id(stayId)}/observations`,
  alerts: () => "/alerts",
  alert: (alertId: string) => `/alerts/${id(alertId)}`,
  alertAcknowledge: (alertId: string) => `/alerts/${id(alertId)}/acknowledge`,
  alertResolve: (alertId: string) => `/alerts/${id(alertId)}/resolve`,
  alertRules: () => "/alerts/rules",
  replayStays: () => "/replay/stays",
  replayStay: (stayId: string) => `/replay/stays/${id(stayId)}`,
  replaySnapshot: (stayId: string) => `/replay/stays/${id(stayId)}/snapshot`,
  replayEvents: (stayId: string) => `/replay/stays/${id(stayId)}/events`,
  riskModelStatus: () => "/risk-model/status",
  analyticsSources: () => "/analytics/sources",
  analyticsOverview: () => "/analytics/overview",
  analyticsQuality: () => "/analytics/data-quality",
  analyticsAlerts: () => "/analytics/alerts",
  analyticsEvaluation: () => "/analytics/evaluation",
  assistantStatus: () => "/assistant/status",
  assistantAsk: () => "/assistant/ask",
  assistantSession: (sessionId: string) => `/assistant/sessions/${id(sessionId)}`,
  virtualHospitalFeed: () => "/virtual-hospital/feed",
  virtualHospitalStays: () => "/virtual-hospital/stays",
  virtualHospitalLive: (stayId: string) => `/virtual-hospital/stays/${id(stayId)}/live`,
} as const;
