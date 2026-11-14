"""Deterministic unit normalisation. Original values/units are never modified.

Rules (recorded per row in ``observations.normalization_rule``):
  identity              unit equals the item's verified unit; canonical unit unchanged
  fahrenheit_to_celsius °F -> °C via (F - 32) * 5 / 9, rounded to 2 decimals
  (none)                unit missing, unexpected or not convertible -> normalized = NULL

No plausibility judgement is made: a Celsius-item value of 99.0 normalises to 99.0 °C
(it is flagged by data-quality checks later, not "fixed" here).
"""

from dataclasses import dataclass

CANONICAL_UNIT = {"°F": "°C"}  # source unit -> canonical unit when they differ


@dataclass(frozen=True)
class Normalized:
    value: float | None
    unit: str | None
    rule: str | None


NOT_NORMALIZED = Normalized(None, None, None)


def fahrenheit_to_celsius(value: float) -> float:
    return round((value - 32.0) * 5.0 / 9.0, 2)


def normalize(value: float, unit: str | None, expected_unit: str) -> Normalized:
    """Normalise ``value`` in ``unit`` for an item whose verified unit is ``expected_unit``."""
    if unit is None or unit != expected_unit:
        return NOT_NORMALIZED  # never guess
    if unit == "°F":
        return Normalized(fahrenheit_to_celsius(value), "°C", "fahrenheit_to_celsius")
    return Normalized(value, unit, "identity")
