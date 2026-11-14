"""Replay response schemas. All times are elapsed seconds relative to ICU admission."""

import uuid
from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.alert_engine.schemas import ReplayAlerts
from app.data_quality.schemas import DataQualityAssessment
from app.models.enums import MeasurementMethod, ObservationType, SourceDataset
from app.schemas.common import ApiModel


class StayPosition(StrEnum):
    """Where a record's charted/start time lies relative to the ICU stay window."""

    BEFORE_ADMISSION = "BEFORE_ADMISSION"
    WITHIN_STAY = "WITHIN_STAY"
    AFTER_DISCHARGE = "AFTER_DISCHARGE"


class ReplayStaySummary(ApiModel):
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    patient_display_identifier: str
    stay_label: str = Field(description="Pseudonymous stay identifier, e.g. MIMIC-DEMO-001-S1.")
    unit_name: str
    source_dataset: SourceDataset
    duration_seconds: int = Field(ge=0, description="Discharge minus admission.")
    observation_count: int = Field(ge=0)
    treatment_segment_count: int = Field(ge=0)


class ObservationSeries(ApiModel):
    observation_type: ObservationType
    measurement_method: MeasurementMethod
    count: int


class OutOfStayCounts(ApiModel):
    """Records linked to the stay whose timing lies outside it (see REPLAY_GUIDE)."""

    observations_charted_before_admission: int = Field(
        description="Included in replay; visible once available (never before t=0)."
    )
    observations_charted_after_discharge: int = Field(description="Excluded from snapshots.")
    observations_available_after_discharge: int = Field(
        description="All observations (any charted time) that become available only after "
        "discharge; excluded from snapshots."
    )
    treatments_started_before_admission: int
    treatments_available_after_discharge: int


class DensityBucket(ApiModel):
    start_seconds: int
    observations: int
    treatment_segments: int


class ReplayMetadata(ReplayStaySummary):
    series: list[ObservationSeries]
    medications: list[str]
    out_of_stay: OutOfStayCounts
    bucket_seconds: int
    availability_density: list[DensityBucket] = Field(
        description="Whole-stay overview of when records become available (seek-bar markers). "
        "Not part of any snapshot."
    )


class ReplayObservation(ApiModel):
    id: uuid.UUID
    observation_type: ObservationType
    measurement_method: MeasurementMethod
    value: float
    unit: str
    normalized_value: float | None
    normalized_unit: str | None
    charted_elapsed_seconds: int = Field(description="Original charted time (may be < 0).")
    recorded_elapsed_seconds: int | None = Field(
        description="Original recorded time, unchanged (may precede the charted time)."
    )
    available_elapsed_seconds: int = Field(
        description="Effective availability (derived); the value is visible from here on."
    )
    stay_position: StayPosition
    source_dataset: SourceDataset
    source_item_identifier: str | None


class LatestValue(ApiModel):
    observation_type: ObservationType
    measurement_method: MeasurementMethod
    observation: ReplayObservation
    age_seconds: int = Field(description="Replay time minus charted time.")


class ReplayTreatmentSegment(ApiModel):
    id: uuid.UUID
    medication_name: str
    order_group: int = Field(
        description="Segments of the same order share a group (rate changes), numbered per "
        "stay in order of first start among the segments returned."
    )
    rate: float | None
    rate_unit: str | None
    amount: float | None
    amount_unit: str | None
    start_elapsed_seconds: int
    end_elapsed_seconds: int | None = Field(
        description="Hidden (null) while the segment is still running at the replay time."
    )
    ongoing: bool
    status: str | None = Field(description="Hidden (null) while ongoing.")
    administration_category: str | None
    available_elapsed_seconds: int
    stay_position: StayPosition
    source_item_identifier: str


class TreatmentState(ApiModel):
    active: list[ReplayTreatmentSegment] = Field(description="Running at the replay time.")
    segments: list[ReplayTreatmentSegment] = Field(
        description="Most recently started available segments (bounded), newest first."
    )
    segments_truncated: bool


class ReplaySnapshot(ApiModel):
    stay: ReplayStaySummary
    elapsed_seconds: int
    is_end: bool
    available_observation_count: int
    available_treatment_segment_count: int
    latest: list[LatestValue] = Field(
        description="Latest available value per (observation type, measurement method)."
    )
    since_seconds: int | None
    new_observations: list[ReplayObservation] = Field(
        description="Observations that became available in (since, t], bounded."
    )
    new_observation_count: int
    new_observations_truncated: bool
    treatments: TreatmentState
    data_quality: DataQualityAssessment = Field(
        description="Data-quality assessment at this replay time, using only data available "
        "by then. Describes the recorded data, not the patient's condition."
    )
    alerts: ReplayAlerts = Field(
        description="Alert-engine alerts reconstructed from data available at this time "
        "(experimental rules; not clinical triage)."
    )


class ReplayEvent(ApiModel):
    kind: Literal["observation", "treatment_segment"]
    available_elapsed_seconds: int
    observation: ReplayObservation | None = None
    treatment_segment: ReplayTreatmentSegment | None = None
