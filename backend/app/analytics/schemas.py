"""Analytics response schemas: aggregates only (no patient, stay or source identifiers)."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.analytics.scope import AnalyticsSource, AnalyticsWindow
from app.data_quality.types import QualityLevel, Severity
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    AlertStatus,
    EvidenceState,
    MeasurementMethod,
    ObservationType,
    SourceDataset,
)
from app.risk_prediction.status import RiskModelStatus
from app.schemas.common import ApiModel

DISCLAIMER = (
    "Descriptive system analytics for a research prototype. They describe what MedSignal "
    "received, how its data-quality checks and experimental alert rules behaved, and how "
    "much activity they produced. They are not a clinical validation and say nothing about "
    "the accuracy of alerts or about patient outcomes."
)


class ScopeInfo(ApiModel):
    source: AnalyticsSource
    source_label: str
    simulated: bool = Field(description="True for simulated data (never real patients).")
    window: AnalyticsWindow
    mode: Literal["REPLAY_HORIZON", "LIVE_WINDOW"] = Field(
        description="REPLAY_HORIZON: elapsed time since each stay's admission (historical "
        "replay). LIVE_WINDOW: wall-clock window ending now (simulated live feed)."
    )
    description: str
    horizon_hours: int | None = Field(
        default=None, description="Replay horizon; null = to each stay's discharge."
    )
    window_start: datetime | None = Field(default=None, description="LIVE_WINDOW only.")
    window_end: datetime | None = Field(default=None, description="LIVE_WINDOW only.")
    stays_included: int = Field(ge=0)
    exposure_stay_days: float = Field(
        ge=0,
        description="ICU stay time inside the scope, in days (the rate denominator). Each "
        "stay counts separately; a patient with two stays counts twice.",
    )
    as_of: datetime = Field(
        description="The single instant all figures refer to. Pass it back as ?as_of= so "
        "every request of one page snapshot shares the same boundary (live window end)."
    )
    generated_at: datetime = Field(description="When this response was built.")
    replay_analysis_computed_at: datetime | None = Field(
        default=None,
        description="Replay sources: when the per-stay replay analysis used here was "
        "computed. It is reused only while the source data are unchanged.",
    )


class Unavailable(ApiModel):
    """A metric that is deliberately not reported, with the reason."""

    metric: str
    reason: str


class CountItem(ApiModel):
    key: str
    label: str
    count: int = Field(ge=0)
    share: float | None = Field(description="count / total; null when the total is 0.")


class Distribution(ApiModel):
    total: int = Field(ge=0)
    items: list[CountItem]


# --- Data overview ------------------------------------------------------------------------


class VolumeBucket(ApiModel):
    index: int = Field(ge=0)
    label: str
    start_offset_seconds: int = Field(
        description="Bucket start: elapsed seconds since admission (replay) or since the "
        "window start (live)."
    )
    open_ended: bool = Field(default=False, description="Last bucket also holds later times.")
    by_availability: int = Field(ge=0, description="Observations that became available.")
    by_charted_time: int = Field(ge=0, description="The same observations, by charted time.")
    exposure_stay_hours: float = Field(ge=0, description="Stay time inside this bucket.")


class DataOverview(ApiModel):
    scope: ScopeInfo
    patients: int = Field(ge=0, description="Distinct patients among included stays.")
    stays: int = Field(ge=0)
    stays_with_observations: int = Field(ge=0)
    observations: int = Field(ge=0, description="Observations available inside the scope.")
    excluded_available_after_cutoff: int = Field(
        ge=0,
        description="Observations of included stays that became available only after the "
        "scope cutoff (end of the replay horizon, discharge, or now); never counted.",
    )
    observations_per_stay_day: float | None
    by_type: Distribution
    by_method: Distribution
    by_source_feed: Distribution = Field(
        description="Provenance feed of the observations (e.g. MIMIC chartevents, FHIR)."
    )
    volume: list[VolumeBucket]
    bucket_minutes: int
    charted_before_origin: int = Field(
        ge=0,
        description="Included observations charted before admission (replay) or before the "
        "window start (live); counted by availability only.",
    )
    notes: list[str]


# --- Data quality --------------------------------------------------------------------------


class StatusCount(ApiModel):
    status: QualityLevel
    count: int = Field(ge=0)
    share: float | None


class FindingCount(ApiModel):
    rule_id: str
    label: str
    dimension: str
    severity: Severity
    checkpoints: int = Field(ge=0, description="Checkpoints at which the rule fired.")
    share_of_checkpoints: float | None


class DimensionBreakdown(ApiModel):
    dimension: str
    label: str
    description: str
    statuses: list[StatusCount]
    checkpoints_flagged: int = Field(
        ge=0, description="Checkpoints with at least one WARNING or FAIL finding."
    )
    findings: list[FindingCount]


class FlaggedCategory(ApiModel):
    observation_type: ObservationType
    rule_id: str
    label: str
    dimension: str
    severity: Severity
    checkpoints: int = Field(ge=0)


class AgeStats(ApiModel):
    observation_type: ObservationType
    checkpoints_with_value: int = Field(ge=0)
    median_minutes: float | None
    p90_minutes: float | None


class DelayStats(ApiModel):
    observations: int = Field(ge=0, description="Observations this delay could be computed for.")
    median_minutes: float | None
    p90_minutes: float | None
    max_minutes: float | None


class TimingSummary(ApiModel):
    availability_delay: DelayStats = Field(
        description="available_at - charted_at: how long after the measurement MedSignal "
        "could first see it (the replay availability rule)."
    )
    recording_delay: DelayStats = Field(
        description="recorded_at - charted_at, only where the source states a recording time."
    )
    receipt_delay: DelayStats | None = Field(
        description="received_at - charted_at, live feeds only (null otherwise)."
    )
    availability_inferred: int = Field(
        ge=0, description="Observations without a source recording time (charted time used)."
    )
    recorded_before_charted: int = Field(
        ge=0, description="Observations stored before their charted time."
    )


class ScreeningSummary(ApiModel):
    screened: int = Field(ge=0)
    flagged: int = Field(ge=0)
    by_rule: list[CountItem]
    by_type: list[CountItem]


class QualityAnalytics(ApiModel):
    scope: ScopeInfo
    checkpoint_interval_minutes: int
    checkpoints: int = Field(ge=0, description="Stay-hours assessed (hourly checkpoints).")
    overall: list[StatusCount]
    dimensions: list[DimensionBreakdown]
    top_flagged: list[FlaggedCategory]
    measurement_age: list[AgeStats]
    timing: TimingSummary
    screening: ScreeningSummary
    not_reported: list[Unavailable]
    notes: list[str]


# --- Alerts -------------------------------------------------------------------------------------


class RuleCount(ApiModel):
    rule_id: str
    title: str
    category: AlertCategory
    count: int = Field(ge=0)
    per_stay_day: float | None


class AlertTrendBucket(ApiModel):
    index: int = Field(ge=0)
    label: str
    start_offset_seconds: int
    open_ended: bool = False
    clinical: int = Field(ge=0)
    verification: int = Field(ge=0)
    exposure_stay_hours: float = Field(ge=0)


class DurationStats(ApiModel):
    count: int = Field(ge=0)
    median_minutes: float | None
    p90_minutes: float | None


class Lifecycle(ApiModel):
    available: bool
    explanation: str
    statuses: list[CountItem] = Field(default_factory=list)
    acknowledged: int | None = None
    resolved: int | None = None
    time_to_acknowledge: DurationStats | None = None
    time_to_resolve: DurationStats | None = None


class AlertAnalytics(ApiModel):
    scope: ScopeInfo
    basis: Literal["RECONSTRUCTED_REPLAY", "PERSISTED_LIVE"]
    basis_explanation: str
    ruleset_version: str
    total: int = Field(ge=0)
    per_stay_day: float | None
    by_category: Distribution
    by_priority: Distribution
    by_category_priority: list[CountItem]
    by_evidence_state: Distribution
    by_rule: list[RuleCount]
    condition_state: Distribution = Field(
        description="Whether each alert's rule condition was still met or had cleared at "
        "the end of the scope."
    )
    condition_duration: DurationStats = Field(
        description="Raised -> condition cleared, for alerts whose condition cleared inside "
        "the scope. A property of the data, not a response time."
    )
    stays_with_alerts: int = Field(ge=0)
    stays_with_clinical_alerts: int = Field(ge=0)
    stays_with_verification_alerts: int = Field(ge=0)
    recurrences: int = Field(
        ge=0, description="Alerts that repeat an earlier alert of the same rule and scope."
    )
    stays_with_recurrence: int = Field(ge=0)
    suppressed_transient: int | None = Field(
        description="Conditions that cleared before the rule's minimum duration (never "
        "alerts). Null where not recorded."
    )
    trend: list[AlertTrendBucket]
    bucket_minutes: int
    lifecycle: Lifecycle
    notes: list[str]


# --- Evaluation summary ----------------------------------------------------------------------


class Statement(ApiModel):
    id: str
    kind: Literal["OBSERVATION", "LIMITATION"]
    text: str
    basis: list[str] = Field(
        description="Response fields (section.field) or documents this statement comes from."
    )


class EvaluationSummary(ApiModel):
    scope: ScopeInfo
    statements: list[Statement]
    not_measured: list[Unavailable] = Field(
        description="Performance metrics MedSignal does not and cannot report."
    )
    risk_model: RiskModelStatus
    disclaimer: str = DISCLAIMER


# --- Source inventory ---------------------------------------------------------------------------


class SourceInventoryItem(ApiModel):
    source: SourceDataset
    label: str
    description: str
    simulated: bool
    analysed: bool
    patients: int = Field(ge=0)
    stays: int = Field(ge=0)
    completed_stays: int = Field(ge=0)
    active_stays: int = Field(ge=0)
    observations: int = Field(ge=0)
    windows: list[AnalyticsWindow]
    default_window: AnalyticsWindow | None
    precomputed: bool | None = Field(
        default=None,
        description="Replay sources: whether the replay analysis is already computed for "
        "the current data (otherwise the first request computes it).",
    )


class SourceInventory(ApiModel):
    generated_at: datetime
    sources: list[SourceInventoryItem] = Field(
        description="One entry per source. Figures are never summed across sources."
    )
    disclaimer: str = DISCLAIMER


# Re-exported for typing convenience in the service modules.
__all__ = [
    "AlertAnalytics",
    "AlertPriority",
    "AlertStatus",
    "DataOverview",
    "EvaluationSummary",
    "EvidenceState",
    "MeasurementMethod",
    "QualityAnalytics",
    "SourceInventory",
]
