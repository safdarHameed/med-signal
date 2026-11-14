"""Feasibility analysis for the candidate outcome on real (MIMIC-IV Demo) data.

Produces aggregate statistics only (no patient-level rows) and applies a feasibility gate
before any model may be trained.

Gate rationale (see docs/CLINICAL_RISK_FEASIBILITY.md §5):
* Development: at least ``MIN_EVENTS_PER_PARAMETER`` (10) *independent* events per
  candidate parameter (Peduzzi et al. 1996, a lower bound; Riley et al. BMJ 2020 usually
  require more). The smallest defensible model uses the latest value and a missingness
  indicator for each of the 7 vitals = 14 parameters -> >= 140 events.
* Validation: at least ``MIN_VALIDATION_EVENTS`` (100) events in a patient-level
  held-out set for stable discrimination/calibration estimates (Vergouwe et al. 2005;
  Collins et al. 2016).
* Events are counted per *patient* (first qualifying initiation), not per assessment
  row: hourly assessments of the same stay are strongly correlated and do not add
  independent information.
"""

import statistics
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_quality.types import ObsView
from app.models import IcuStay, Observation
from app.models.enums import SourceDataset
from app.risk_prediction.courses import Course, Segment, build_courses
from app.risk_prediction.definition import ALLOWED_SOURCES, DEFAULT_DEFINITION, OutcomeDefinition
from app.risk_prediction.features import PREFIX, compute_features, load_segments
from app.risk_prediction.labels import LabelValue, OutcomeLabel, StayContext, label_stay

MIN_EVENTS_PER_PARAMETER = 10
MIN_CANDIDATE_PARAMETERS = 14  # 7 latest values + 7 missingness indicators
MIN_VALIDATION_EVENTS = 100


@dataclass
class StayData:
    context: StayContext
    courses: list[Course]
    segments: list[Segment]


def load_cohort(session: Session, source: SourceDataset) -> list[StayData]:
    if source not in ALLOWED_SOURCES:
        raise ValueError(f"{source} may not be used for outcome analysis")
    stays = session.scalars(
        select(IcuStay)
        .where(IcuStay.source_dataset == source, IcuStay.discharge_time.is_not(None))
        .order_by(IcuStay.admission_time, IcuStay.id)
    ).all()
    out = []
    for s in stays:
        assert s.discharge_time is not None
        segments = load_segments(session, s.id)
        out.append(
            StayData(
                context=StayContext(
                    s.id, s.patient_id, s.source_dataset, s.admission_time, s.discharge_time
                ),
                courses=build_courses(segments, DEFAULT_DEFINITION.course_gap),
                segments=segments,
            )
        )
    return out


def _quantiles(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    v = sorted(values)
    q = statistics.quantiles(v, n=4, method="inclusive") if len(v) > 1 else [v[0]] * 3
    return {
        "min": round(v[0], 2),
        "p25": round(q[0], 2),
        "median": round(q[1], 2),
        "p75": round(q[2], 2),
        "max": round(v[-1], 2),
        "n": len(v),
    }


def first_course_profile(cohort: list[StayData], d: OutcomeDefinition) -> dict[str, int]:
    c: Counter[str] = Counter()
    for sd in cohort:
        if not sd.courses:
            c["no_vasopressor"] += 1
            continue
        first = min(sd.courses, key=lambda x: x.start)
        adm = sd.context.admission
        if first.start < adm:
            c["started_before_icu_admission"] += 1
        elif first.start <= adm + d.warmup:
            c["started_within_warmup"] += 1
        elif first.duration < d.min_course_duration:
            c["after_warmup_short_course"] += 1
        else:
            c["after_warmup_qualifying_course"] += 1
    return dict(sorted(c.items()))


def predictor_coverage(
    cohort: list[StayData], labels: list[OutcomeLabel], session: Session
) -> dict[str, Any]:
    """Feature coverage at determinate eligible assessments (POSITIVE/NEGATIVE)."""
    by_stay: dict[uuid.UUID, list[OutcomeLabel]] = defaultdict(list)
    for lab in labels:
        if lab.label in (LabelValue.POSITIVE, LabelValue.NEGATIVE):
            by_stay[lab.stay_id].append(lab)
    contexts = {sd.context.stay_id: sd for sd in cohort}
    missing: Counter[str] = Counter()
    unit_bad: Counter[str] = Counter()
    trend: Counter[str] = Counter()
    ages: dict[str, list[float]] = defaultdict(list)
    dq: Counter[str] = Counter()
    n = 0
    for stay_id, labs in by_stay.items():
        obs = [
            ObsView.from_model(o)
            for o in session.scalars(select(Observation).where(Observation.icu_stay_id == stay_id))
        ]
        sd = contexts[stay_id]
        for lab in labs:
            f = compute_features(obs, lab.assessment_time, sd.context.admission)
            n += 1
            dq[f["dq_overall_status"]] += 1
            for p in PREFIX.values():
                missing[p] += f[f"{p}_missing"]
                unit_bad[p] += f[f"{p}_unit_unrecognised"]
                trend[p] += f[f"{p}_delta_per_hour"] is not None
                if f[f"{p}_age_minutes"] is not None:
                    ages[p].append(f[f"{p}_age_minutes"])

    def pct(c: Counter[str]) -> dict[str, float | None]:
        return {p: round(100 * c[p] / n, 1) if n else None for p in PREFIX.values()}

    return {
        "assessments": n,
        "missing_pct": pct(missing),
        "unit_unrecognised_pct": pct(unit_bad),
        "trend_available_pct": pct(trend),
        "age_minutes": {p: _quantiles(ages[p]) for p in PREFIX.values()},
        "data_quality_overall": dict(sorted(dq.items())),
    }


def analyse(
    session: Session,
    source: SourceDataset = SourceDataset.MIMIC_IV_DEMO,
    d: OutcomeDefinition = DEFAULT_DEFINITION,
    *,
    with_predictors: bool = True,
) -> dict[str, Any]:
    cohort = load_cohort(session, source)
    labels = [lab for sd in cohort for lab in label_stay(sd.context, sd.courses, d)]
    by_label = Counter(lab.label.value for lab in labels)
    by_reason = Counter(
        f"{lab.label.value}:{lab.reason.value}" for lab in labels if lab.reason is not None
    )
    pos = [lab for lab in labels if lab.label == LabelValue.POSITIVE]
    neg = [lab for lab in labels if lab.label == LabelValue.NEGATIVE]
    event_stays = {lab.stay_id for lab in pos}
    event_patients = {lab.patient_id for lab in pos}
    eligible_stays = {lab.stay_id for lab in labels if lab.eligible}
    stays_per_patient = Counter(sd.context.patient_id for sd in cohort)
    patient_event_stays = Counter(
        sd.context.patient_id for sd in cohort if sd.context.stay_id in event_stays
    )
    first_events = {}
    for lab in pos:
        if lab.event_elapsed_seconds is not None:
            first_events[lab.stay_id] = lab.event_elapsed_seconds / 3600
    lead_hours = [
        (lab.event_elapsed_seconds - lab.assessment_elapsed_seconds) / 3600
        for lab in pos
        if lab.event_elapsed_seconds is not None
    ]
    per_stay_meds: Counter[str] = Counter()
    seen: set[uuid.UUID] = set()
    for lab in pos:
        if lab.stay_id not in seen:
            seen.add(lab.stay_id)
            per_stay_meds["+".join(lab.provenance.get("event_medications", []))] += 1

    independent_events = len(event_patients)
    dev_needed = MIN_EVENTS_PER_PARAMETER * MIN_CANDIDATE_PARAMETERS
    gate = {
        "independent_events_patients": independent_events,
        "event_stays": len(event_stays),
        "required_for_development": dev_needed,
        "required_for_validation": MIN_VALIDATION_EVENTS,
        "required_total": dev_needed + MIN_VALIDATION_EVENTS,
        "passed": independent_events >= dev_needed + MIN_VALIDATION_EVENTS,
        "rationale": (
            f">= {MIN_EVENTS_PER_PARAMETER} events per parameter x "
            f"{MIN_CANDIDATE_PARAMETERS} minimal parameters for development plus >= "
            f"{MIN_VALIDATION_EVENTS} events in a patient-level validation set."
        ),
    }
    report: dict[str, Any] = {
        "dataset": source.value,
        "full_mimic_iv_available": False,
        "definition": d.describe(),
        "cohort": {
            "patients": len(stays_per_patient),
            "completed_stays": len(cohort),
            "stays_with_any_vasopressor": sum(1 for sd in cohort if sd.courses),
            "patients_with_multiple_stays": sum(1 for n in stays_per_patient.values() if n > 1),
            "total_courses": sum(len(sd.courses) for sd in cohort),
            "stays_with_reinitiation_courses": sum(1 for sd in cohort if len(sd.courses) > 1),
            "first_course": first_course_profile(cohort, d),
        },
        "assessments": {
            "total": len(labels),
            "by_label": dict(sorted(by_label.items())),
            "by_reason": dict(sorted(by_reason.items())),
            "stays_with_eligible_assessments": len(eligible_stays),
            "positives_using_data_after_horizon": sum(
                1 for lab in pos if lab.used_data_after_horizon
            ),
            "assessment_prevalence_pct": round(100 * len(pos) / (len(pos) + len(neg)), 2)
            if pos or neg
            else None,
        },
        "events": {
            "stays_with_event": len(event_stays),
            "patients_with_event": len(event_patients),
            "patients_with_events_in_multiple_stays": sum(
                1 for n in patient_event_stays.values() if n > 1
            ),
            "stay_level_prevalence_pct": round(100 * len(event_stays) / len(eligible_stays), 1)
            if eligible_stays
            else None,
            "event_hours_after_admission": _quantiles(list(first_events.values())),
            "lead_time_hours_assessment_to_event": _quantiles(lead_hours),
            "event_medications_by_stay": dict(per_stay_meds.most_common()),
        },
        "gate": gate,
    }
    if with_predictors:
        report["predictors"] = predictor_coverage(cohort, labels, session)
    return report
