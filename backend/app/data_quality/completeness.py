"""Completeness: were the expected measurement types recorded within their windows?

Absence is reported as a WARNING with the explicit caveat that charting schedules and
clinical context (not device failure) usually explain it. FAIL only when *no* expected
type was recorded in its window. Before the start-up grace period the dimension is
INSUFFICIENT_DATA rather than "missing".
"""

from datetime import datetime, timedelta

from app.data_quality.config import MonitoringProfile
from app.data_quality.findings import age_seconds, finding
from app.data_quality.schemas import DimensionResult
from app.data_quality.types import ObsView, QualityLevel, Severity

DIMENSION = "completeness"


def assess_completeness(
    available: list[ObsView], at: datetime, admission: datetime, profile: MonitoringProfile
) -> DimensionResult:
    if age_seconds(at, admission) < profile.completeness_grace_min * 60:
        return DimensionResult(
            dimension=DIMENSION,
            status=QualityLevel.INSUFFICIENT_DATA,
            summary=f"Too early to judge: completeness is assessed from "
            f"{profile.completeness_grace_min} min after admission.",
            assessed_items=0,
            findings=[],
        )
    missing = []
    for obs_type in profile.expected_types:
        window = profile.completeness_window_min[obs_type]
        start = at - timedelta(minutes=window)
        if not any(
            o.observation_type == obs_type and start < o.charted_at <= at for o in available
        ):
            missing.append((obs_type, window))

    findings = [
        finding(
            "COMPLETE-MISSING",
            DIMENSION,
            Severity.WARNING,
            f"No {t.value.replace('_', ' ').lower()} charted in the last {w} min. This may "
            "reflect the charting schedule or clinical context, not a device fault.",
            threshold=f"expected within {w} min",
            observation_type=t,
        )
        for t, w in missing
    ]
    expected = len(profile.expected_types)
    if len(missing) == expected:
        status, summary = (
            QualityLevel.FAIL,
            "None of the expected measurements were charted in their windows.",
        )
    elif missing:
        status = QualityLevel.WARNING
        summary = (
            f"{expected - len(missing)} of {expected} expected measurement types "
            f"charted in their windows; missing: "
            + ", ".join(t.value.replace("_", " ").lower() for t, _ in missing)
            + "."
        )
    else:
        status, summary = (
            QualityLevel.GOOD,
            f"All {expected} expected measurement types charted in their windows.",
        )
    return DimensionResult(
        dimension=DIMENSION,
        status=status,
        summary=summary,
        assessed_items=expected,
        findings=findings,
    )
