"""Helpers shared by the dimension modules."""

from collections.abc import Iterable
from datetime import datetime

from app.data_quality.schemas import DimensionResult, QualityFinding
from app.data_quality.types import SEVERITY_RANK, ObsView, QualityLevel, Severity
from app.models.enums import ObservationType


def finding(
    rule_id: str,
    dimension: str,
    severity: Severity,
    message: str,
    *,
    obs: Iterable[ObsView] = (),
    value: float | None = None,
    unit: str | None = None,
    threshold: str | None = None,
    observation_type: ObservationType | None = None,
    **details: object,
) -> QualityFinding:
    items = list(obs)
    # Attribute a type/method only when every referenced observation shares it.
    types = {o.observation_type for o in items}
    methods = {o.measurement_method for o in items}
    return QualityFinding(
        rule_id=rule_id,
        dimension=dimension,
        severity=severity,
        message=message,
        observation_type=observation_type or (types.pop() if len(types) == 1 else None),
        measurement_method=methods.pop() if len(methods) == 1 else None,
        observation_ids=[o.id for o in items],
        value=value,
        unit=unit,
        threshold=threshold,
        details={k: v for k, v in details.items() if v is not None},
    )


def level_of(severity: Severity) -> QualityLevel:
    return {
        Severity.FAIL: QualityLevel.FAIL,
        Severity.WARNING: QualityLevel.WARNING,
        Severity.INFO: QualityLevel.GOOD,
    }[severity]


def worst(levels: Iterable[QualityLevel]) -> QualityLevel | None:
    assessed = [lv for lv in levels if lv in SEVERITY_RANK]
    return max(assessed, key=SEVERITY_RANK.__getitem__) if assessed else None


def result(
    dimension: str,
    findings: list[QualityFinding],
    assessed_items: int,
    *,
    empty_summary: str,
    good_summary: str,
    issue_summary: str,
) -> DimensionResult:
    """Status = worst finding severity; INSUFFICIENT_DATA when nothing could be assessed."""
    if assessed_items == 0:
        return DimensionResult(
            dimension=dimension,
            status=QualityLevel.INSUFFICIENT_DATA,
            summary=empty_summary,
            assessed_items=0,
            findings=findings,
        )
    status = worst(level_of(f.severity) for f in findings) or QualityLevel.GOOD
    summary = good_summary if status == QualityLevel.GOOD else issue_summary
    return DimensionResult(
        dimension=dimension,
        status=status,
        summary=summary,
        assessed_items=assessed_items,
        findings=findings,
    )


def minutes(seconds: float) -> str:
    total = round(seconds / 60)
    hours, mins = divmod(total, 60)
    return f"{hours} h {mins:02d} min" if hours else f"{mins} min"


def age_seconds(at: datetime, ts: datetime) -> int:
    return int((at - ts).total_seconds())
