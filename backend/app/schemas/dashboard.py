"""Response schema for ``GET /api/v1/dashboard/overview``.

One request returns everything the Overview page needs, computed from a single
consistent snapshot so that metrics, table, distribution and alerts agree.
"""

import uuid
from datetime import date, datetime

from pydantic import Field

from app.models.enums import (
    AlertPriority,
    AlertStatus,
    AlertType,
    DataReliability,
    RiskLevel,
)
from app.schemas.common import ApiModel


class DashboardMetrics(ApiModel):
    monitored_patients: int = Field(ge=0, description="Distinct patients with an active ICU stay.")
    elevated_risk: int = Field(
        ge=0,
        description="Monitored patients whose latest *stored* risk label is HIGH. Only the "
        "seeded demo records carry such labels (hand-assigned, illustrative); they are not "
        "model predictions and the UI does not display them (no clinical prediction model "
        "exists).",
    )
    alerts_requiring_review: int = Field(ge=0, description="Alerts in NEW status.")
    data_verification_needed: int = Field(
        ge=0,
        description="Monitored patients whose derived reliability is STALE, INCOMPLETE "
        "or UNVERIFIED.",
    )


class RiskDistribution(ApiModel):
    """Monitored patients by latest *stored* risk label; the buckets sum to
    monitored_patients. Seeded illustrative labels only, never model output; not displayed
    in the UI."""

    low: int = Field(ge=0)
    moderate: int = Field(ge=0)
    high: int = Field(ge=0)
    unknown: int = Field(ge=0, description="Latest assessment exists with level UNKNOWN.")
    not_assessed: int = Field(ge=0, description="No risk assessment exists.")


class VitalReading(ApiModel):
    value: float
    unit: str
    charted_at: datetime


class PatientVitals(ApiModel):
    """Latest available value per type; null when no observation exists."""

    heart_rate: VitalReading | None
    oxygen_saturation: VitalReading | None
    systolic_blood_pressure: VitalReading | None
    diastolic_blood_pressure: VitalReading | None


class MonitoredPatientRow(ApiModel):
    patient_id: uuid.UUID
    display_identifier: str
    icu_stay_id: uuid.UUID
    unit_name: str
    risk_level: RiskLevel | None = Field(description="Latest risk level; null if never assessed.")
    risk_assessed_at: datetime | None
    vitals: PatientVitals
    data_reliability: DataReliability
    data_quality_assessed_at: datetime | None
    last_updated_at: datetime | None = Field(
        description="charted_at of the most recent observation of any type; null if none."
    )


class DashboardAlert(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_display_identifier: str
    alert_type: AlertType
    priority: AlertPriority
    status: AlertStatus
    title: str
    description: str
    triggered_at: datetime


class AlertTrendPoint(ApiModel):
    day: date = Field(description="UTC calendar day.")
    total: int = Field(ge=0)
    by_type: dict[AlertType, int] = Field(description="Every alert type is present (0 if none).")


class DashboardOverview(ApiModel):
    environment: str = Field(description="Backend ENVIRONMENT setting, e.g. 'development'.")
    generated_at: datetime
    data_sources: list[str] = Field(
        description="Distinct observation sources among monitored patients (provenance)."
    )
    metrics: DashboardMetrics
    risk_distribution: RiskDistribution
    patients: list[MonitoredPatientRow] = Field(
        description="All monitored patients, highest risk first."
    )
    recent_alerts: list[DashboardAlert] = Field(
        description="Open (NEW/ACKNOWLEDGED) alerts, by priority then most recent."
    )
    alert_trends: list[AlertTrendPoint] = Field(
        description="Alerts triggered per UTC day for the trend window, oldest first."
    )
    alert_trend_days: int = Field(ge=1)
