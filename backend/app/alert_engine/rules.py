"""Alert rule definitions (pure data; no thresholds live outside config.py)."""

from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum

from app.models.enums import AlertCategory, AlertPriority, MeasurementMethod, ObservationType


class Comparator(StrEnum):
    LT = "<"
    LE = "<="
    GE = ">="
    GT = ">"

    def holds(self, value: float, threshold: float) -> bool:
        return {
            Comparator.LT: value < threshold,
            Comparator.LE: value <= threshold,
            Comparator.GE: value >= threshold,
            Comparator.GT: value > threshold,
        }[self]


@dataclass(frozen=True)
class ThresholdSource:
    reference: str
    note: str


@dataclass(frozen=True)
class ClinicalRule:
    """Threshold rule: the latest ``consecutive`` values of the current series all meet
    ``comparator threshold``; or, with ``trend_drop``, the current value is at least
    ``trend_drop`` lower than the highest value of the same series within ``trend_window``.
    """

    rule_id: str
    title: str
    description: str
    observation_type: ObservationType
    unit: str  # canonical unit of the threshold
    priority: AlertPriority
    explanation: str
    source: ThresholdSource
    limitations: tuple[str, ...]
    applicable_methods: frozenset[MeasurementMethod] = frozenset(MeasurementMethod)
    comparator: Comparator | None = None
    threshold: float | None = None
    consecutive: int = 1
    persistence: timedelta | None = None  # minimum span of the consecutive values
    trend_drop: float | None = None
    trend_window: timedelta | None = None
    category: AlertCategory = AlertCategory.CLINICAL_OBSERVATION

    @property
    def condition(self) -> str:
        if self.trend_drop is not None and self.trend_window is not None:
            hours = self.trend_window.total_seconds() / 3600
            return f"fall of ≥ {self.trend_drop:g} {self.unit} within {hours:g} h (same method)"
        assert self.comparator is not None and self.threshold is not None
        text = f"{self.comparator.value} {self.threshold:g} {self.unit}"
        if self.consecutive > 1:
            text += f" on {self.consecutive} consecutive values"
            if self.persistence:
                text += f" spanning ≥ {int(self.persistence.total_seconds() // 60)} min"
        return text


@dataclass(frozen=True)
class VerificationRule:
    """Data-verification alert raised from data-quality findings of one dimension."""

    rule_id: str
    title: str
    description: str
    dimension: str  # data-quality dimension
    finding_rule_ids: frozenset[str] = field(default_factory=frozenset)  # empty = any
    excluded_finding_rule_ids: frozenset[str] = field(default_factory=frozenset)
    # Raise only after the condition has held this long (suppresses transient episodes).
    min_duration: timedelta = timedelta(0)
    priority_on_fail: AlertPriority = AlertPriority.MEDIUM
    priority_on_warning: AlertPriority = AlertPriority.LOW
    explanation: str = ""
    limitations: tuple[str, ...] = ()
    category: AlertCategory = AlertCategory.DATA_VERIFICATION

    def matches(self, dimension: str, finding_rule_id: str) -> bool:
        if dimension != self.dimension or finding_rule_id in self.excluded_finding_rule_ids:
            return False
        return not self.finding_rule_ids or finding_rule_id in self.finding_rule_ids
