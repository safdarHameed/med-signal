"""Plausibility: unit-aware data-validity screening of individual values.

Values are converted to the rule's canonical unit only by deterministic rules:
  1. stored normalized value, if its unit is the canonical unit;
  2. the original value, if its unit is the canonical unit (alias-aware);
  3. °F → °C for temperature (same formula as ingestion);
otherwise the value is NOT assessed (unknown unit), never guessed. Original values are
never modified. Outcomes: FAIL = cannot be a valid recording; WARNING = possible but
should be verified. These are not clinical normal ranges.
"""

from app.data_quality.config import (
    FAHRENHEIT_UNITS,
    UNIT_ALIASES,
    MonitoringProfile,
    PlausibilityRule,
)
from app.data_quality.findings import finding, result
from app.data_quality.schemas import DimensionResult, QualityFinding
from app.data_quality.types import ObsView, Severity
from app.models.enums import ObservationType

DIMENSION = "plausibility"


def canonical_value(o: ObsView, rule: PlausibilityRule) -> tuple[float, str] | None:
    """(value in rule.unit, how it was obtained) or None if the unit is not recognised."""
    accepted = UNIT_ALIASES.get(rule.unit, frozenset({rule.unit}))
    if o.normalized_value is not None and o.normalized_unit in accepted:
        return o.normalized_value, "normalized"
    if o.unit in accepted:
        return o.value, "original"
    if rule.unit == "°C" and o.unit in FAHRENHEIT_UNITS:
        return round((o.value - 32.0) * 5.0 / 9.0, 2), "converted °F→°C"
    return None


def check_value(o: ObsView, rule: PlausibilityRule) -> QualityFinding | None:
    converted = canonical_value(o, rule)
    label = o.observation_type.value.replace("_", " ").lower()
    if converted is None:
        return finding(
            "PLAUS-UNIT-UNRECOGNISED",
            DIMENSION,
            Severity.WARNING,
            f"The unit '{o.unit}' of this {label} is not recognised, so it was not assessed.",
            obs=[o],
            value=o.value,
            unit=o.unit,
        )
    value, how = converted
    unit = rule.unit
    hint: str | None = None
    if (
        o.observation_type == ObservationType.TEMPERATURE
        and o.unit not in FAHRENHEIT_UNITS
        and 86 <= value <= 113
    ):
        hint = "Value is in the typical Fahrenheit range; possibly °F recorded as °C."
    if rule.fail_below is not None and value < rule.fail_below:
        return finding(
            "PLAUS-INVALID-LOW",
            DIMENSION,
            Severity.FAIL,
            f"{label.capitalize()} of {value:g} {unit} cannot be a valid recording.",
            obs=[o],
            value=value,
            unit=unit,
            threshold=f"< {rule.fail_below:g} {unit}",
            conversion=how,
            hint=hint,
        )
    if rule.fail_above is not None and value > rule.fail_above:
        return finding(
            "PLAUS-INVALID-HIGH",
            DIMENSION,
            Severity.FAIL,
            f"{label.capitalize()} of {value:g} {unit} cannot be a valid recording.",
            obs=[o],
            value=value,
            unit=unit,
            threshold=f"> {rule.fail_above:g} {unit}",
            conversion=how,
            hint=hint,
        )
    if rule.review_below is not None and value < rule.review_below:
        return finding(
            "PLAUS-REVIEW-LOW",
            DIMENSION,
            Severity.WARNING,
            f"{label.capitalize()} of {value:g} {unit} is unusually low; verify the measurement.",
            obs=[o],
            value=value,
            unit=unit,
            threshold=f"< {rule.review_below:g} {unit}",
            conversion=how,
        )
    if rule.review_above is not None and value > rule.review_above:
        return finding(
            "PLAUS-REVIEW-HIGH",
            DIMENSION,
            Severity.WARNING,
            f"{label.capitalize()} of {value:g} {unit} is unusually high; verify the measurement.",
            obs=[o],
            value=value,
            unit=unit,
            threshold=f"> {rule.review_above:g} {unit}",
            conversion=how,
        )
    return None


def assess_plausibility(window: list[ObsView], profile: MonitoringProfile) -> DimensionResult:
    checked = [o for o in window if o.observation_type in profile.plausibility]
    findings = [
        f
        for o in checked
        if (f := check_value(o, profile.plausibility[o.observation_type])) is not None
    ]
    flagged = len({i for f in findings for i in f.observation_ids})
    return result(
        DIMENSION,
        findings,
        len(checked),
        empty_summary="No recent measurements to check.",
        good_summary=f"All {len(checked)} recent values passed the screening bounds.",
        issue_summary=f"{flagged} of {len(checked)} recent values need attention.",
    )
