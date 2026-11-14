"""Freshness: is the most recent value of each measurement type recent enough?

* Age = assessment instant minus charted time of the value (how old the measurement is).
  Only values *available* at the instant are considered, so a value charted earlier but
  entered later is invisible until it is available; its availability lag is reported.
* Per type, the **freshest method** decides (e.g. a fresh arterial pressure means
  blood pressure is not stale even if the last cuff reading is old).
* Stale ≠ missing: a type with no value yet is INSUFFICIENT_DATA here and is handled by
  completeness.
"""

from dataclasses import dataclass
from datetime import datetime

from app.data_quality.config import FreshnessRule, MonitoringProfile
from app.data_quality.findings import age_seconds, finding, minutes, worst
from app.data_quality.schemas import DimensionResult, QualityFinding
from app.data_quality.types import ObsView, QualityLevel, Severity
from app.models.enums import MeasurementMethod, ObservationType

DIMENSION = "freshness"


@dataclass(frozen=True)
class ValueFreshness:
    status: QualityLevel
    age_seconds: int
    stale_after_seconds: int


def classify(age: int, rule: FreshnessRule) -> QualityLevel:
    if age > rule.fail_after_min * 60:
        return QualityLevel.FAIL
    if age > rule.warning_after_min * 60:
        return QualityLevel.WARNING
    return QualityLevel.GOOD


def value_freshness(o: ObsView, at: datetime, rule: FreshnessRule) -> ValueFreshness:
    age = age_seconds(at, o.charted_at)
    return ValueFreshness(classify(age, rule), age, rule.warning_after_min * 60)


def assess_freshness(
    latest: dict[tuple[ObservationType, MeasurementMethod], ObsView],
    at: datetime,
    admission: datetime,
    profile: MonitoringProfile,
) -> tuple[DimensionResult, dict[tuple[ObservationType, MeasurementMethod], ValueFreshness]]:
    per_value = {
        key: value_freshness(o, at, profile.freshness[key[0]])
        for key, o in latest.items()
        if key[0] in profile.freshness
    }
    findings: list[QualityFinding] = []
    type_levels: list[QualityLevel] = []
    elapsed = age_seconds(at, admission)

    for obs_type, rule in profile.freshness.items():
        candidates = [(k, v) for k, v in per_value.items() if k[0] == obs_type]
        if not candidates:
            if elapsed > rule.warning_after_min * 60:
                findings.append(
                    finding(
                        "FRESH-NO-VALUE",
                        DIMENSION,
                        Severity.INFO,
                        f"No {obs_type.value.replace('_', ' ').lower()} has been recorded yet; "
                        "freshness cannot be judged (see completeness).",
                        observation_type=obs_type,
                    )
                )
            continue
        key, best = min(candidates, key=lambda kv: (kv[1].age_seconds, kv[0][1].value))
        type_levels.append(best.status)
        if best.status == QualityLevel.GOOD:
            continue
        o = latest[key]
        severity = Severity.FAIL if best.status == QualityLevel.FAIL else Severity.WARNING
        limit = rule.fail_after_min if severity == Severity.FAIL else rule.warning_after_min
        findings.append(
            finding(
                "FRESH-VERY-STALE" if severity == Severity.FAIL else "FRESH-STALE",
                DIMENSION,
                severity,
                f"Latest {obs_type.value.replace('_', ' ').lower()} was charted "
                f"{minutes(best.age_seconds)} ago (expected about every "
                f"{rule.expected_interval_min} min; stale after {limit} min).",
                obs=[o],
                threshold=f"> {limit} min",
                age_seconds=best.age_seconds,
                availability_lag_seconds=age_seconds(o.available_at, o.charted_at),
            )
        )

    status = worst(type_levels)
    if status is None:
        return DimensionResult(
            dimension=DIMENSION,
            status=QualityLevel.INSUFFICIENT_DATA,
            summary="No measurements available yet to judge freshness.",
            assessed_items=0,
            findings=findings,
        ), per_value
    stale = [f for f in findings if f.severity != Severity.INFO]
    summary = (
        f"All {len(type_levels)} measured types are recent."
        if status == QualityLevel.GOOD
        else f"{len(stale)} of {len(type_levels)} measured types are stale."
    )
    return DimensionResult(
        dimension=DIMENSION,
        status=status,
        summary=summary,
        assessed_items=len(type_levels),
        findings=findings,
    ), per_value
