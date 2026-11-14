"""Clinical observation rule evaluation (pure) with data-quality-aware evidence.

For each rule, the *current series* is the measurement method (among the rule's
applicable methods) whose most recent value is newest: a newer compatible measurement
(e.g. an arterial value after an older cuff value) supersedes older-method values, which
are kept only as context. Values are compared in canonical units (same conversion as the
data-quality engine). Nothing is discarded because of poor quality: instead the evidence
state records whether the triggering data can support the condition:

  CLINICAL_CONCERN                no quality problem with the triggering values
  MEASUREMENT_NEEDS_VERIFICATION  plausibility/consistency warning, method not stated for
                                  blood pressure, or the latest value is overdue
  INSUFFICIENT_INFORMATION        a triggering value is physiologically implausible
                                  (plausibility FAIL), so the condition is unsupported

Priority always comes from the rule; data quality never lowers or raises it.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.alert_engine.config import RULESET_VERSION
from app.alert_engine.rules import ClinicalRule
from app.data_quality.config import PLAUSIBILITY
from app.data_quality.plausibility import canonical_value
from app.data_quality.schemas import DataQualityAssessment, QualityFinding
from app.data_quality.types import ObsView, QualityLevel, Severity, sort_key
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    EvidenceState,
    MeasurementMethod,
    ObservationType,
)

BP_TYPES = frozenset(
    {
        ObservationType.SYSTOLIC_BLOOD_PRESSURE,
        ObservationType.DIASTOLIC_BLOOD_PRESSURE,
        ObservationType.MEAN_ARTERIAL_PRESSURE,
    }
)


@dataclass(frozen=True)
class Match:
    rule_id: str
    category: AlertCategory
    scope_type: ObservationType | None
    scope_method: MeasurementMethod | None
    priority: AlertPriority
    evidence_state: EvidenceState
    title: str
    summary: str
    evidence: dict[str, Any] = field(default_factory=dict)
    rule_version: str = RULESET_VERSION

    @property
    def key(self) -> tuple[str, str, str]:
        return (
            self.rule_id,
            self.scope_type.value if self.scope_type else "*",
            self.scope_method.value if self.scope_method else "*",
        )

    @property
    def observation_ids(self) -> tuple[str, ...]:
        return tuple(o["id"] for o in self.evidence.get("observations", []))


def canonical(o: ObsView) -> float | None:
    converted = canonical_value(o, PLAUSIBILITY[o.observation_type])
    return None if converted is None else converted[0]


def obs_evidence(o: ObsView) -> dict[str, Any]:
    """Measurement context (internal id only; no source identifiers)."""
    return {
        "id": str(o.id),
        "observation_type": o.observation_type.value,
        "measurement_method": o.measurement_method.value,
        "value": o.value,
        "unit": o.unit,
        "canonical_value": canonical(o),
        "charted_at": o.charted_at,
        "recorded_at": o.recorded_at,
        "received_at": o.received_at,
        "available_at": o.available_at,
        "source_dataset": o.source_dataset.value,
    }


def finding_evidence(f: QualityFinding) -> dict[str, Any]:
    return {
        "rule_id": f.rule_id,
        "dimension": f.dimension,
        "severity": f.severity.value,
        "message": f.message,
    }


def current_series(available: list[ObsView], rule: ClinicalRule) -> list[ObsView]:
    """Latest-first values of the method whose latest value is newest."""
    candidates = sorted(
        (
            o
            for o in available
            if o.observation_type == rule.observation_type
            and o.measurement_method in rule.applicable_methods
        ),
        key=sort_key,
    )
    if not candidates:
        return []
    method = candidates[0].measurement_method
    return [o for o in candidates if o.measurement_method == method]


def _condition_values(series: list[ObsView], rule: ClinicalRule) -> list[ObsView] | None:
    """Triggering values if the rule's condition holds on the current series, else None."""
    if not series:
        return None
    if rule.trend_drop is not None and rule.trend_window is not None:
        latest = series[0]
        value = canonical(latest)
        window = [
            o
            for o in series[1:]
            if latest.charted_at - rule.trend_window <= o.charted_at < latest.charted_at
        ]
        earlier = [(canonical(o), o) for o in window]
        valid = [(v, o) for v, o in earlier if v is not None]
        if value is None or not valid:
            return None
        peak_value, peak = max(valid, key=lambda vo: (vo[0], -vo[1].charted_at.timestamp()))
        return [latest, peak] if peak_value - value >= rule.trend_drop else None
    assert rule.comparator is not None and rule.threshold is not None
    used = series[: rule.consecutive]
    if len(used) < rule.consecutive:
        return None
    for o in used:
        v = canonical(o)
        if v is None or not rule.comparator.holds(v, rule.threshold):
            return None
    if rule.persistence is not None and used[0].charted_at - used[-1].charted_at < rule.persistence:
        return None
    return used


def _evidence_state(
    rule: ClinicalRule, used: list[ObsView], quality: DataQualityAssessment
) -> tuple[EvidenceState, list[QualityFinding], list[str]]:
    ids = {o.id for o in used}
    related = [
        f
        for d in quality.dimensions
        for f in d.findings
        if f.severity != Severity.INFO and ids & set(f.observation_ids)
    ]
    reasons: list[str] = []
    state = EvidenceState.CLINICAL_CONCERN
    if any(f.dimension == "plausibility" and f.severity == Severity.FAIL for f in related):
        return (
            EvidenceState.INSUFFICIENT_INFORMATION,
            related,
            ["A triggering value is outside the physiologically plausible range."],
        )
    if any(f.dimension in {"plausibility", "consistency"} for f in related):
        reasons.append("A triggering value has a plausibility or consistency warning.")
    latest = used[0]
    if rule.observation_type in BP_TYPES and latest.measurement_method == MeasurementMethod.UNKNOWN:
        reasons.append("The blood-pressure measurement method is not stated.")
    for mq in quality.measurements:
        if mq.observation_id == latest.id and mq.freshness_status in (
            QualityLevel.WARNING,
            QualityLevel.FAIL,
        ):
            reasons.append("The latest value is older than expected (overdue).")
    if reasons:
        state = EvidenceState.MEASUREMENT_NEEDS_VERIFICATION
    return state, related, reasons


def evaluate_rule(
    rule: ClinicalRule,
    available: list[ObsView],
    quality: DataQualityAssessment,
    at: datetime,
) -> Match | None:
    series = current_series(available, rule)
    used = _condition_values(series, rule)
    if used is None:
        return None
    state, related, reasons = _evidence_state(rule, used, quality)
    latest = used[0]
    superseded = sorted(
        {
            o.measurement_method.value
            for o in available
            if o.observation_type == rule.observation_type
            and o.measurement_method != latest.measurement_method
        }
    )
    value = canonical(latest)
    summary = (
        f"{rule.description} Latest: {value:g} {rule.unit}."
        if value is not None
        else rule.description
    )
    if reasons:
        summary += " " + " ".join(reasons)
    return Match(
        rule_id=rule.rule_id,
        category=rule.category,
        scope_type=rule.observation_type,
        scope_method=latest.measurement_method,
        priority=rule.priority,
        evidence_state=state,
        title=rule.title,
        summary=summary,
        evidence={
            "evaluated_at": at,
            "condition": rule.condition,
            "observations": [obs_evidence(o) for o in used],
            "quality_findings": [finding_evidence(f) for f in related],
            "evidence_notes": reasons,
            "other_methods_present": superseded,
        },
    )


def evaluate_clinical(
    rules: tuple[ClinicalRule, ...],
    available: list[ObsView],
    quality: DataQualityAssessment,
    at: datetime,
) -> list[Match]:
    return [m for r in rules if (m := evaluate_rule(r, available, quality, at)) is not None]
