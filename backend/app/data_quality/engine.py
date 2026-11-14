"""Assessment orchestration.

``assess`` is a pure, deterministic function of (observations, instant, admission,
profile). It first discards every observation not yet *available* at the instant
(mirroring ``Observation.available_at_expression``), so supplying extra or future data
can never change the result for an earlier instant.

Overall status: the most severe status among assessed dimensions (FAIL > WARNING >
GOOD). Dimensions with INSUFFICIENT_DATA / NOT_ASSESSED do not lower it but are listed.
If no dimension could be assessed, the overall status is INSUFFICIENT_DATA.
Reliability index: mean over assessed dimensions of GOOD=1, WARNING=0.5, FAIL=0 —
an experimental summary, not a probability; the status and findings remain primary.
"""

import uuid
from datetime import datetime, timedelta

from app.data_quality.completeness import assess_completeness
from app.data_quality.config import DEFAULT_PROFILE, MonitoringProfile
from app.data_quality.consistency import assess_consistency
from app.data_quality.findings import worst
from app.data_quality.freshness import ValueFreshness, assess_freshness
from app.data_quality.plausibility import assess_plausibility
from app.data_quality.provenance import assess_provenance
from app.data_quality.schemas import (
    DataQualityAssessment,
    DimensionResult,
    MeasurementQuality,
    QualityFinding,
)
from app.data_quality.types import (
    SEVERITY_RANK,
    ObsView,
    QualityLevel,
    Severity,
    latest_by_type_and_method,
)
from app.models.enums import MeasurementMethod, ObservationType

DISCLAIMER = (
    "Experimental data-quality indicators for a research prototype. They describe the "
    "recorded data, not the patient's condition, and are not clinically validated."
)
SCORE = {QualityLevel.GOOD: 1.0, QualityLevel.WARNING: 0.5, QualityLevel.FAIL: 0.0}
DIMENSION_ORDER = ("freshness", "completeness", "plausibility", "consistency", "provenance")


def available_at(observations: list[ObsView], at: datetime) -> list[ObsView]:
    return [o for o in observations if o.available_at <= at]


def review_window(
    available: list[ObsView], at: datetime, profile: MonitoringProfile
) -> list[ObsView]:
    start = at - timedelta(minutes=profile.review_window_min)
    return [o for o in available if start < o.charted_at <= at]


def overall(dimensions: list[DimensionResult]) -> tuple[QualityLevel, str, float | None]:
    assessed = [d for d in dimensions if d.status in SEVERITY_RANK]
    not_assessed = [d.dimension for d in dimensions if d.status not in SEVERITY_RANK]
    status = worst(d.status for d in assessed)
    if status is None:
        return (
            QualityLevel.INSUFFICIENT_DATA,
            "No dimension could be assessed with the data available at this time.",
            None,
        )
    drivers = [d.dimension for d in assessed if d.status == status]
    text = (
        f"Overall {status.value} = most severe result among assessed dimensions "
        f"({', '.join(drivers)})."
    )
    if not_assessed:
        text += f" Not assessable yet: {', '.join(not_assessed)}."
    index = round(sum(SCORE[d.status] for d in assessed) / len(assessed), 3)
    return status, text, index


def _measurements(
    latest: dict[tuple[ObservationType, MeasurementMethod], ObsView],
    freshness: dict[tuple[ObservationType, MeasurementMethod], ValueFreshness],
    findings_by_obs: dict[uuid.UUID, list[QualityFinding]],
) -> list[MeasurementQuality]:
    out = []
    for key in sorted(latest, key=lambda k: (k[0].value, k[1].value)):
        o = latest[key]
        fresh = freshness.get(key)
        if fresh is None:
            continue
        own = findings_by_obs.get(o.id, [])
        fresher = [
            k[1]
            for k, v in freshness.items()
            if k[0] == key[0] and k != key and v.age_seconds < fresh.age_seconds
        ]
        superseded = (
            min(fresher, key=lambda m: freshness[(key[0], m)].age_seconds) if fresher else None
        )
        own_freshness = [] if superseded is not None else [fresh.status]
        severities = own_freshness + [
            QualityLevel.FAIL if f.severity == Severity.FAIL else QualityLevel.WARNING
            for f in own
            if f.severity != Severity.INFO
        ]
        out.append(
            MeasurementQuality(
                observation_type=key[0],
                measurement_method=key[1],
                observation_id=o.id,
                age_seconds=fresh.age_seconds,
                freshness_status=fresh.status,
                stale_after_seconds=fresh.stale_after_seconds,
                superseded_by_method=superseded,
                status=worst(severities) or QualityLevel.GOOD,
                findings=own,
            )
        )
    return out


def assess(
    observations: list[ObsView],
    at: datetime,
    admission: datetime,
    *,
    profile: MonitoringProfile = DEFAULT_PROFILE,
) -> DataQualityAssessment:
    available = available_at(observations, at)
    latest = latest_by_type_and_method(available)
    window = review_window(available, at, profile)

    freshness_result, per_value = assess_freshness(latest, at, admission, profile)
    dimensions = [
        freshness_result,
        assess_completeness(available, at, admission, profile),
        assess_plausibility(window, profile),
        assess_consistency(window, profile),
        assess_provenance(window, admission),
    ]
    status, explanation, index = overall(dimensions)

    findings_by_obs: dict[uuid.UUID, list[QualityFinding]] = {}
    for dim in dimensions:
        for f in dim.findings:
            if f.dimension == "provenance" and f.severity == Severity.INFO:
                continue  # context only; not attached to individual values
            for oid in f.observation_ids:
                findings_by_obs.setdefault(oid, []).append(f)

    return DataQualityAssessment(
        profile=profile.name,
        assessed_elapsed_seconds=int((at - admission).total_seconds()),
        overall_status=status,
        overall_explanation=explanation,
        reliability_index=index,
        dimensions=dimensions,
        measurements=_measurements(latest, per_value, findings_by_obs),
        observations_considered=len(available),
        disclaimer=DISCLAIMER,
    )


__all__ = ["DIMENSION_ORDER", "QualityFinding", "assess"]
