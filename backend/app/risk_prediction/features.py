"""Leakage-safe feature extraction at an assessment time (pure core + DB loader).

Rules:
* Only observations *available* at ``at`` are used: the same rule as replay,
  ``ObsView.available_at`` (= ``Observation.available_at_expression()``, including
  MedSignal receipt time). Treatment information uses the segment availability time.
* Measurement (charted) time drives ages and trends; availability only gates inclusion.
* No imputation: a missing value is ``None`` with an explicit ``*_missing`` indicator.
  Missing measurements are never replaced by "normal" values.
* Values are taken in the canonical unit of the data-quality plausibility rules (same
  conversion logic); an unrecognised unit yields ``None`` plus ``*_unit_unrecognised``.
* No identifiers (patient, stay, source ids) are ever part of a feature vector.
* Deterministic: same observations + same ``at`` -> identical output (stable ordering).
"""

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_quality.config import DEFAULT_PROFILE, PLAUSIBILITY, MonitoringProfile
from app.data_quality.engine import assess
from app.data_quality.plausibility import canonical_value
from app.data_quality.types import ObsView, sort_key
from app.models import IcuStay, Observation, TreatmentEvent
from app.models.enums import ObservationType
from app.risk_prediction.courses import Segment

FEATURE_SET_VERSION = "0.1"
TREND_LOOKBACK = timedelta(hours=6)
TREND_MIN_GAP = timedelta(minutes=30)
COUNT_WINDOW = timedelta(hours=6)

TYPES = tuple(ObservationType)
PREFIX = {
    ObservationType.HEART_RATE: "hr",
    ObservationType.RESPIRATORY_RATE: "rr",
    ObservationType.OXYGEN_SATURATION: "spo2",
    ObservationType.SYSTOLIC_BLOOD_PRESSURE: "sbp",
    ObservationType.DIASTOLIC_BLOOD_PRESSURE: "dbp",
    ObservationType.MEAN_ARTERIAL_PRESSURE: "map",
    ObservationType.TEMPERATURE: "temp",
}


def _canonical(o: ObsView) -> float | None:
    converted = canonical_value(o, PLAUSIBILITY[o.observation_type])
    return None if converted is None else converted[0]


def compute_features(
    observations: Iterable[ObsView],
    at: datetime,
    admission: datetime,
    *,
    vasopressor_segments: Iterable[Segment] = (),
    profile: MonitoringProfile = DEFAULT_PROFILE,
) -> dict[str, Any]:
    available = sorted((o for o in observations if o.available_at <= at), key=sort_key)
    f: dict[str, Any] = {
        "feature_set_version": FEATURE_SET_VERSION,
        "hours_since_admission": round((at - admission).total_seconds() / 3600, 3),
    }
    for otype in TYPES:
        p = PREFIX[otype]
        series = [o for o in available if o.observation_type == otype]  # latest first
        latest = series[0] if series else None
        f[f"{p}_missing"] = latest is None
        value = _canonical(latest) if latest else None
        f[f"{p}_unit_unrecognised"] = latest is not None and value is None
        f[f"{p}_value"] = value
        f[f"{p}_method"] = latest.measurement_method.value if latest else None
        f[f"{p}_age_minutes"] = (
            round((at - latest.charted_at).total_seconds() / 60, 1) if latest else None
        )
        f[f"{p}_count_6h"] = sum(1 for o in series if o.charted_at > at - COUNT_WINDOW)
        # Trend: same method, previous value charted at least TREND_MIN_GAP earlier.
        prev = None
        if latest is not None:
            prev = next(
                (
                    o
                    for o in series[1:]
                    if o.measurement_method == latest.measurement_method
                    and latest.charted_at - TREND_LOOKBACK
                    <= o.charted_at
                    <= latest.charted_at - TREND_MIN_GAP
                ),
                None,
            )
        prev_value = _canonical(prev) if prev else None
        f[f"{p}_prev_value"] = prev_value
        if value is not None and prev_value is not None and prev is not None and latest:
            hours = (latest.charted_at - prev.charted_at).total_seconds() / 3600
            f[f"{p}_delta_per_hour"] = round((value - prev_value) / hours, 3)
        else:
            f[f"{p}_delta_per_hour"] = None
    quality = assess(available, at, admission, profile=profile)
    f["dq_overall_status"] = quality.overall_status.value
    for dim in quality.dimensions:
        f[f"dq_{dim.dimension}_status"] = dim.status.value
    # Treatment history known (available) by `at`. Uses availability, not start time.
    f["vasopressor_known_started"] = any(s.available <= at for s in vasopressor_segments)
    return f


def load_segments(session: Session, stay_id: uuid.UUID) -> list[Segment]:
    rows = session.execute(
        select(
            TreatmentEvent.start_time,
            TreatmentEvent.end_time,
            TreatmentEvent.available_at_expression(),
            TreatmentEvent.medication_name,
        )
        .where(TreatmentEvent.icu_stay_id == stay_id)
        .order_by(TreatmentEvent.start_time, TreatmentEvent.id)
    ).all()
    return [Segment(start=r[0], end=r[1], available=r[2], medication=r[3]) for r in rows]


def extract_features(session: Session, stay_id: uuid.UUID, at: datetime) -> dict[str, Any]:
    """Feature vector for one stay at ``at`` (database-backed, bounded queries)."""
    stay = session.get(IcuStay, stay_id)
    if stay is None:
        raise LookupError("stay not found")
    # All observations of the stay available at `at` (bounded to one stay), so trends and
    # counts match compute_features on a full in-memory history exactly.
    observations = [
        ObsView.from_model(o)
        for o in session.scalars(
            select(Observation).where(
                Observation.icu_stay_id == stay_id,
                Observation.available_at_expression() <= at,
            )
        )
    ]
    segments = [s for s in load_segments(session, stay_id) if s.available <= at]
    return compute_features(observations, at, stay.admission_time, vasopressor_segments=segments)
