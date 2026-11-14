"""Alert-engine API schemas (no raw source identifiers; replay output uses elapsed time)."""

from typing import Any, Literal

from pydantic import Field

from app.alert_engine.config import (
    CLINICAL_RULES,
    CLINICAL_RULES_BY_ID,
    RULESET_VERSION,
    VERIFICATION_RULES,
    VERIFICATION_RULES_BY_ID,
)
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    EvidenceState,
    MeasurementMethod,
    ObservationType,
)
from app.schemas.common import ApiModel

DISCLAIMER = (
    "Experimental, rule-based software review prompts for a research prototype. Not "
    "clinically validated, not a diagnosis and not clinical triage. Thresholds require "
    "clinical review before any real-world use. No prediction model is used."
)


class RuleInfo(ApiModel):
    rule_id: str
    category: AlertCategory
    title: str
    description: str
    condition: str
    observation_type: ObservationType | None = None
    applicable_methods: list[MeasurementMethod] = Field(default_factory=list)
    priority: str = Field(
        description="Configured software review priority (or FAIL/WARNING mapping)."
    )
    explanation: str
    source: str
    source_note: str
    limitations: list[str]
    version: str = RULESET_VERSION


def rule_info(rule_id: str) -> RuleInfo | None:
    if (c := CLINICAL_RULES_BY_ID.get(rule_id)) is not None:
        return RuleInfo(
            rule_id=c.rule_id,
            category=c.category,
            title=c.title,
            description=c.description,
            condition=c.condition,
            observation_type=c.observation_type,
            applicable_methods=sorted(c.applicable_methods),
            priority=c.priority.value,
            explanation=c.explanation,
            source=c.source.reference,
            source_note=c.source.note,
            limitations=list(c.limitations),
        )
    if (v := VERIFICATION_RULES_BY_ID.get(rule_id)) is not None:
        minutes = int(v.min_duration.total_seconds() // 60)
        return RuleInfo(
            rule_id=v.rule_id,
            category=v.category,
            title=v.title,
            description=v.description,
            condition=f"data-quality {v.dimension} finding of severity WARNING or FAIL"
            + (f", persisting ≥ {minutes} min" if minutes else ""),
            priority=(
                f"{v.priority_on_fail.value} if FAIL, {v.priority_on_warning.value} if WARNING"
            ),
            explanation=v.explanation,
            source="MedSignal data-quality engine (docs/DATA_QUALITY_GUIDE.md)",
            source_note="Derived from data-quality findings; not a clinical criterion.",
            limitations=list(v.limitations),
        )
    return None


class Ruleset(ApiModel):
    version: str = RULESET_VERSION
    experimental: bool = True
    disclaimer: str = DISCLAIMER
    rules: list[RuleInfo]


def ruleset() -> Ruleset:
    ids = [r.rule_id for r in CLINICAL_RULES] + [r.rule_id for r in VERIFICATION_RULES]
    return Ruleset(rules=[info for i in ids if (info := rule_info(i)) is not None])


class ReplayAlertObservation(ApiModel):
    id: str
    observation_type: ObservationType
    measurement_method: MeasurementMethod
    value: float
    unit: str
    canonical_value: float | None
    charted_elapsed_seconds: int
    available_elapsed_seconds: int
    source_dataset: str


class ReplayAlertFinding(ApiModel):
    rule_id: str
    dimension: str
    severity: str
    message: str


class ReplayAlert(ApiModel):
    episode_id: str = Field(description="Stable id of the alert episode within this stay.")
    rule_id: str
    rule_version: str
    category: AlertCategory
    priority: AlertPriority
    evidence_state: EvidenceState
    title: str
    summary: str
    scope_observation_type: ObservationType | None
    scope_measurement_method: MeasurementMethod | None
    state: Literal["ACTIVE", "CLEARED"]
    condition_onset_elapsed_seconds: int
    raised_elapsed_seconds: int
    cleared_elapsed_seconds: int | None
    condition: str | None = None
    observations: list[ReplayAlertObservation] = Field(default_factory=list)
    quality_findings: list[ReplayAlertFinding] = Field(default_factory=list)
    evidence_notes: list[str] = Field(default_factory=list)


class ReplayAlerts(ApiModel):
    """Alerts as the engine would have shown them at the replay time (reconstructed from
    data available then; no lifecycle actions exist for historical data)."""

    evaluated_elapsed_seconds: int
    ruleset_version: str = RULESET_VERSION
    active: list[ReplayAlert]
    recently_cleared: list[ReplayAlert] = Field(
        description="Episodes cleared in the last 6 hours before the replay time."
    )
    counts: dict[str, int] = Field(
        description="Raised episodes so far by category/state, plus pending and suppressed."
    )
    disclaimer: str = DISCLAIMER


class LifecycleRequest(ApiModel):
    note: str | None = Field(default=None, max_length=500)


def jsonable(value: Any) -> Any:
    """Datetimes -> ISO strings, recursively (for JSONB evidence)."""
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value
