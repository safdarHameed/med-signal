"""Data-quality response schemas (no raw source identifiers, elapsed times only)."""

import uuid
from typing import Any

from pydantic import Field

from app.data_quality.types import QualityLevel, Severity
from app.models.enums import MeasurementMethod, ObservationType
from app.schemas.common import ApiModel


class QualityFinding(ApiModel):
    rule_id: str = Field(description="Stable rule identifier (see DATA_QUALITY_GUIDE).")
    dimension: str
    severity: Severity
    message: str = Field(description="Plain-language explanation.")
    observation_type: ObservationType | None = None
    measurement_method: MeasurementMethod | None = None
    observation_ids: list[uuid.UUID] = Field(default_factory=list)
    value: float | None = None
    unit: str | None = None
    threshold: str | None = Field(default=None, description="Applicable limit or interval.")
    details: dict[str, Any] = Field(default_factory=dict)


class DimensionResult(ApiModel):
    dimension: str
    status: QualityLevel
    summary: str
    assessed_items: int = Field(ge=0)
    findings: list[QualityFinding]


class MeasurementQuality(ApiModel):
    """Quality context for one latest value (one observation type + method)."""

    observation_type: ObservationType
    measurement_method: MeasurementMethod
    observation_id: uuid.UUID
    age_seconds: int = Field(description="Assessment time minus charted time.")
    freshness_status: QualityLevel
    stale_after_seconds: int
    superseded_by_method: MeasurementMethod | None = Field(
        default=None,
        description="Another method of the same type has a more recent value (e.g. an "
        "arterial line while the last cuff reading is old); this value's own age then does "
        "not drive its status.",
    )
    status: QualityLevel = Field(
        description="Worst status among this value's findings (freshness counts only when "
        "the value is not superseded)."
    )
    findings: list[QualityFinding]


class DataQualityAssessment(ApiModel):
    profile: str
    assessed_elapsed_seconds: int = Field(description="Replay time the assessment refers to.")
    overall_status: QualityLevel
    overall_explanation: str
    reliability_index: float | None = Field(
        description="Experimental summary in [0, 1]: mean of assessed dimensions with "
        "GOOD=1, WARNING=0.5, FAIL=0. Not a probability or validated confidence; it never "
        "replaces overall_status or the individual findings."
    )
    dimensions: list[DimensionResult]
    measurements: list[MeasurementQuality]
    observations_considered: int
    disclaimer: str
