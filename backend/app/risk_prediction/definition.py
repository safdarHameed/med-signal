"""Versioned candidate outcome definition (NOT a clinical deterioration definition)."""

from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Any

from app.models.enums import SourceDataset

# Only real, de-identified data may be used for labels. Synthetic sources are refused.
ALLOWED_SOURCES = frozenset({SourceDataset.MIMIC_IV_DEMO})


@dataclass(frozen=True)
class OutcomeDefinition:
    """New vasopressor initiation within ``horizon`` after an assessment time.

    * Treatments: the MIMIC-ingested vasopressor items (norepinephrine, phenylephrine,
      vasopressin, epinephrine, dopamine; continuous infusions).
    * A *course* is a run of vasopressor rate segments (any of these drugs) separated by
      gaps of at most ``course_gap``; rate changes, pauses and drug switches inside a
      course are not initiations.
    * Incident outcome: only the first course of an ICU stay counts. An assessment time
      after any vasopressor course has started in the stay is INELIGIBLE.
    * A course shorter than ``min_course_duration`` is ambiguous (possibly
      peri-procedural or a bolus-like use) and makes the label INDETERMINATE, never
      POSITIVE or NEGATIVE.
    * Assessment grid: every ``assessment_interval`` from admission + ``warmup`` to
      discharge. Assessments whose horizon extends past ICU discharge are INDETERMINATE
      unless an event already occurred (events after discharge are not observable).
    """

    name: str = "vasopressor_initiation_6h"
    version: str = "0.1"
    horizon: timedelta = timedelta(hours=6)
    course_gap: timedelta = timedelta(minutes=60)
    min_course_duration: timedelta = timedelta(minutes=30)
    warmup: timedelta = timedelta(hours=1)
    assessment_interval: timedelta = timedelta(hours=1)

    @property
    def id(self) -> str:
        return f"{self.name}/{self.version}"

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id}
        for key, value in asdict(self).items():
            if isinstance(value, timedelta):
                out[f"{key}_minutes"] = value.total_seconds() / 60
            else:
                out[key] = value
        return out


DEFAULT_DEFINITION = OutcomeDefinition()
