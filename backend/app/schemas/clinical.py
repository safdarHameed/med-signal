"""Response schemas for patients, stays, observations and assessments."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field, computed_field

from app.models.enums import (
    MeasurementMethod,
    ObservationType,
    QualityStatus,
    RiskLevel,
    SourceDataset,
)
from app.schemas.common import ApiModel

# --- ICU stays -----------------------------------------------------------------


class IcuStayRead(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    admission_identifier: str
    unit_name: str
    admission_time: datetime
    discharge_time: datetime | None

    @computed_field(description="True while the stay has no discharge time.")  # type: ignore[prop-decorator]
    @property
    def is_active(self) -> bool:
        return self.discharge_time is None


# --- Assessments ---------------------------------------------------------------


class RiskAssessmentRead(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    icu_stay_id: uuid.UUID | None
    assessment_time: datetime
    risk_level: RiskLevel
    risk_score: float | None
    prediction_horizon_minutes: int | None
    model_name: str | None
    model_version: str | None
    contributing_factors: list[dict[str, Any]]
    created_at: datetime


class RiskSummary(ApiModel):
    """Compact view of a patient's latest risk assessment (for list rows)."""

    id: uuid.UUID
    risk_level: RiskLevel
    risk_score: float | None
    assessment_time: datetime


class DataQualityAssessmentRead(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    icu_stay_id: uuid.UUID | None
    assessment_time: datetime
    freshness_status: QualityStatus
    completeness_status: QualityStatus
    plausibility_status: QualityStatus
    consistency_status: QualityStatus
    reliability_score: float | None
    findings: list[dict[str, Any]]
    method_name: str | None
    method_version: str | None
    created_at: datetime


class LatestRiskAssessmentResponse(ApiModel):
    patient_id: uuid.UUID
    as_of: datetime | None = Field(description="Cut-off applied, if any.")
    assessment: RiskAssessmentRead | None = Field(
        description="Latest assessment, or null when none exists."
    )


class LatestDataQualityResponse(ApiModel):
    patient_id: uuid.UUID
    as_of: datetime | None = Field(description="Cut-off applied, if any.")
    assessment: DataQualityAssessmentRead | None = Field(
        description="Latest assessment, or null when none exists."
    )


# --- Patients ------------------------------------------------------------------


class PatientRead(ApiModel):
    """Raw source identifiers are deliberately not part of any API schema."""

    id: uuid.UUID
    patient_identifier: str
    display_identifier: str
    source_dataset: SourceDataset
    created_at: datetime
    updated_at: datetime


class PatientListItem(PatientRead):
    latest_stay: IcuStayRead | None = Field(description="Most recent ICU stay by admission time.")
    latest_risk: RiskSummary | None = Field(description="Most recent risk assessment, if any.")


class PatientDetail(PatientRead):
    latest_stay: IcuStayRead | None
    stays: list[IcuStayRead] = Field(description="All ICU stays, most recent admission first.")


# --- Observations --------------------------------------------------------------


class ObservationRead(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    icu_stay_id: uuid.UUID | None
    observation_type: ObservationType
    numeric_value: float
    unit: str
    charted_at: datetime = Field(description="When the measurement was taken.")
    recorded_at: datetime | None = Field(
        description="When the measurement became available in the source system, if known."
    )
    source: str
    source_reference: str | None
    source_dataset: SourceDataset
    measurement_method: MeasurementMethod = Field(
        description="NON_INVASIVE / ARTERIAL / ... ; UNKNOWN when the source does not state it."
    )
    normalized_value: float | None = Field(
        description="Deterministic conversion to a canonical unit (original value unchanged)."
    )
    normalized_unit: str | None


class LatestObservationsResponse(ApiModel):
    patient_id: uuid.UUID
    as_of: datetime | None = Field(
        description="Only observations available at or before this time were considered."
    )
    observations: dict[ObservationType, ObservationRead | None] = Field(
        description="One entry per supported observation type; null when none is available."
    )
