"""Outcome-label generation (pure, deterministic).

Labels are research targets for a *candidate operational escalation proxy*. They are not
clinical diagnoses and are never exposed as such.

Label semantics for an assessment time ``t`` (definition: see ``definition.py``):

  INELIGIBLE     a vasopressor course had already started at or before ``t`` in this stay
                 (including infusions running on ICU arrival), so a *new* initiation is
                 not possible under the incident definition
  POSITIVE       the stay's first course starts in (t, t + horizon] and lasts at least
                 ``min_course_duration``
  INDETERMINATE  the first course in (t, t + horizon] is shorter than
                 ``min_course_duration`` (ambiguous, possibly peri-procedural), or no
                 course occurs but the horizon extends beyond ICU discharge (not observable)
  NEGATIVE       no course starts in (t, t + horizon] and the horizon is fully observed

Missing or ambiguous treatment history never becomes NEGATIVE: such cases are
INDETERMINATE or INELIGIBLE with an explicit reason.

Look-ahead: labels intentionally use treatment records after ``t`` (that is what an
outcome is). Classifying a course as long enough can require up to
``min_course_duration`` beyond the horizon; such labels are flagged
(``used_data_after_horizon``). Labels are never used as features.
"""

import math
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.models.enums import SourceDataset
from app.risk_prediction.courses import Course
from app.risk_prediction.definition import ALLOWED_SOURCES, OutcomeDefinition


class LabelValue(StrEnum):
    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"
    INELIGIBLE = "INELIGIBLE"
    INDETERMINATE = "INDETERMINATE"


class LabelReason(StrEnum):
    VASOPRESSOR_BEFORE_ICU_ADMISSION = "vasopressor_started_before_icu_admission"
    VASOPRESSOR_ALREADY_STARTED = "vasopressor_course_started_at_or_before_assessment"
    SHORT_COURSE_IN_HORIZON = "short_course_in_horizon_possibly_periprocedural"
    HORIZON_BEYOND_DISCHARGE = "horizon_extends_beyond_icu_discharge"


@dataclass(frozen=True)
class StayContext:
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    source_dataset: SourceDataset
    admission: datetime
    discharge: datetime


@dataclass(frozen=True)
class OutcomeLabel:
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    assessment_time: datetime
    assessment_elapsed_seconds: int
    definition_id: str
    label: LabelValue
    eligible: bool
    event_time: datetime | None = None
    event_elapsed_seconds: int | None = None
    reason: LabelReason | None = None
    used_data_after_horizon: bool = False
    provenance: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["label"] = self.label.value
        d["reason"] = self.reason.value if self.reason else None
        return d


def assessment_times(stay: StayContext, d: OutcomeDefinition) -> list[datetime]:
    """Grid from admission + warmup, every interval, strictly before discharge."""
    times = []
    t = stay.admission + d.warmup
    while t < stay.discharge:
        times.append(t)
        t += d.assessment_interval
    return times


def _elapsed(stay: StayContext, ts: datetime) -> int:
    return math.floor((ts - stay.admission).total_seconds())


def label_stay(
    stay: StayContext, courses: list[Course], d: OutcomeDefinition
) -> list[OutcomeLabel]:
    if stay.source_dataset not in ALLOWED_SOURCES:
        raise ValueError(f"labels may not be generated from {stay.source_dataset} data")
    ordered = sorted(courses, key=lambda c: c.start)
    first = ordered[0] if ordered else None
    provenance = {
        "source_dataset": stay.source_dataset.value,
        "treatment_source": "treatment_events (MIMIC-IV icu/inputevents, vasopressor items)",
        "pre_icu_treatment_observed": False,
    }
    labels: list[OutcomeLabel] = []
    for t in assessment_times(stay, d):

        def make(
            label: LabelValue,
            *,
            eligible: bool,
            reason: LabelReason | None = None,
            event: Course | None = None,
            after_horizon: bool = False,
            t: datetime = t,
        ) -> OutcomeLabel:
            prov: dict[str, Any] = dict(provenance)
            if event is not None:
                prov["event_medications"] = list(event.medications)
            return OutcomeLabel(
                stay_id=stay.stay_id,
                patient_id=stay.patient_id,
                assessment_time=t,
                assessment_elapsed_seconds=_elapsed(stay, t),
                definition_id=d.id,
                label=label,
                eligible=eligible,
                event_time=event.start if event else None,
                event_elapsed_seconds=_elapsed(stay, event.start) if event else None,
                reason=reason,
                used_data_after_horizon=after_horizon,
                provenance=prov,
            )

        horizon_end = t + d.horizon
        if first is not None and first.start <= t:
            reason = (
                LabelReason.VASOPRESSOR_BEFORE_ICU_ADMISSION
                if first.start < stay.admission
                else LabelReason.VASOPRESSOR_ALREADY_STARTED
            )
            labels.append(make(LabelValue.INELIGIBLE, eligible=False, reason=reason))
        elif first is not None and first.start <= horizon_end:
            if first.duration >= d.min_course_duration:
                labels.append(
                    make(
                        LabelValue.POSITIVE,
                        eligible=True,
                        event=first,
                        after_horizon=first.start + d.min_course_duration > horizon_end,
                    )
                )
            else:
                labels.append(
                    make(
                        LabelValue.INDETERMINATE,
                        eligible=True,
                        event=first,
                        reason=LabelReason.SHORT_COURSE_IN_HORIZON,
                    )
                )
        elif horizon_end > stay.discharge:
            labels.append(
                make(
                    LabelValue.INDETERMINATE,
                    eligible=True,
                    reason=LabelReason.HORIZON_BEYOND_DISCHARGE,
                )
            )
        else:
            labels.append(make(LabelValue.NEGATIVE, eligible=True))
    return labels
