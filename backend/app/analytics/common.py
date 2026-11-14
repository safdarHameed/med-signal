"""Shared pieces: the in-scope stay frame, buckets, distributions, percentiles, labels."""

import math
import statistics
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alert_engine.config import CLINICAL_RULES_BY_ID, VERIFICATION_RULES_BY_ID
from app.analytics.schemas import CountItem, Distribution, ScopeInfo
from app.analytics.scope import MAX_BUCKETS, MAX_STAYS, SOURCE_META, Scope, bucket_count
from app.analytics.study import StayStudy, replay_computed_at, replay_studies, study_stays
from app.core.errors import InvalidRequestError
from app.models import IcuStay
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    AlertStatus,
    EvidenceState,
    MeasurementMethod,
    ObservationType,
)

# --- labels ----------------------------------------------------------------------------------

TYPE_LABEL = {
    ObservationType.HEART_RATE: "Heart rate",
    ObservationType.RESPIRATORY_RATE: "Respiratory rate",
    ObservationType.OXYGEN_SATURATION: "SpO2",
    ObservationType.SYSTOLIC_BLOOD_PRESSURE: "Systolic BP",
    ObservationType.DIASTOLIC_BLOOD_PRESSURE: "Diastolic BP",
    ObservationType.MEAN_ARTERIAL_PRESSURE: "Mean arterial pressure",
    ObservationType.TEMPERATURE: "Temperature",
}
METHOD_LABEL = {
    MeasurementMethod.NON_INVASIVE: "Non-invasive (cuff)",
    MeasurementMethod.ARTERIAL: "Arterial line",
    MeasurementMethod.MANUAL: "Manual",
    MeasurementMethod.VENTILATOR: "Ventilator",
    MeasurementMethod.OTHER: "Other",
    MeasurementMethod.UNKNOWN: "Not stated by source",
}
CATEGORY_LABEL = {
    AlertCategory.CLINICAL_OBSERVATION: "Clinical observation",
    AlertCategory.DATA_VERIFICATION: "Data verification",
}
PRIORITY_ORDER = (
    AlertPriority.CRITICAL,
    AlertPriority.HIGH,
    AlertPriority.MEDIUM,
    AlertPriority.LOW,
)
PRIORITY_LABEL = {p: p.value.title() for p in AlertPriority}
EVIDENCE_LABEL = {
    EvidenceState.CLINICAL_CONCERN: "Rule met by data without quality problems",
    EvidenceState.MEASUREMENT_NEEDS_VERIFICATION: "Triggering measurement needs verification",
    EvidenceState.INSUFFICIENT_INFORMATION: "Insufficient information",
    EvidenceState.DATA_PROBLEM: "Data problem (verification alert)",
}
STATUS_LABEL = {
    AlertStatus.NEW: "New",
    AlertStatus.ACKNOWLEDGED: "Acknowledged",
    AlertStatus.RESOLVED: "Resolved",
    AlertStatus.DISMISSED: "Dismissed",
}
DIMENSIONS: dict[str, tuple[str, str]] = {
    "freshness": (
        "Freshness",
        "Is the latest value of each measurement recent enough? Age is measured from the "
        "charted time (when the measurement was taken).",
    ),
    "completeness": (
        "Completeness",
        "Were the expected measurement types charted within their windows? A missing value "
        "is often explained by the charting schedule or clinical context, not a device fault.",
    ),
    "plausibility": (
        "Plausibility",
        "Are recent values possible recordings of the stated quantity and unit? Screening "
        "bounds, not clinical reference ranges.",
    ),
    "consistency": (
        "Consistency",
        "Do related recent values agree, e.g. diastolic below systolic?",
    ),
    "provenance": (
        "Provenance",
        "Is the source, measurement method and timing information of recent values complete?",
    ),
}
DQ_RULE_LABEL = {
    "FRESH-STALE": "Latest value older than its charting interval (stale)",
    "FRESH-VERY-STALE": "Latest value far older than its charting interval (very stale)",
    "FRESH-NO-VALUE": "No value recorded yet (context only)",
    "COMPLETE-MISSING": "Expected measurement not charted in its window",
    "PLAUS-INVALID-LOW": "Value below the valid recording bound",
    "PLAUS-INVALID-HIGH": "Value above the valid recording bound",
    "PLAUS-REVIEW-LOW": "Unusually low value; verify the recording",
    "PLAUS-REVIEW-HIGH": "Unusually high value; verify the recording",
    "PLAUS-UNIT-UNRECOGNISED": "Unit not recognised; value not assessed",
    "CONS-DBP-ABOVE-SBP": "Diastolic above systolic",
    "CONS-DBP-EQUALS-SBP": "Diastolic equal to systolic",
    "CONS-MAP-OUTSIDE-RANGE": "MAP outside the diastolic-systolic range",
    "CONS-TEMPERATURE-UNITS-DISAGREE": "Celsius and Fahrenheit temperatures disagree",
    "CONS-CROSS-METHOD-NOT-COMPARED": "Different methods not compared (context only)",
    "PROV-UNSPECIFIED-SOURCE": "No recorded source dataset",
    "PROV-MISSING-SOURCE-REFERENCE": "Missing source table or item reference",
    "PROV-BP-METHOD-UNKNOWN": "Blood-pressure method not stated (arterial vs cuff unknown)",
    "PROV-AVAILABILITY-INFERRED": "No source recording time; availability inferred",
    "PROV-RECORDED-BEFORE-CHARTED": "Stored before its charted time (context only)",
    "PROV-CHARTED-BEFORE-ADMISSION": "Charted before ICU admission (context only)",
    "PROV-NOT-NORMALIZED": "No normalized value (context only)",
    "PROV-SYNTHETIC-DATA": "Synthetic demonstration records (context only)",
}


def dq_label(rule_id: str) -> str:
    return DQ_RULE_LABEL.get(rule_id, rule_id)


def alert_rule_title(rule_id: str) -> str:
    rule = CLINICAL_RULES_BY_ID.get(rule_id) or VERIFICATION_RULES_BY_ID.get(rule_id)
    return rule.title if rule is not None else rule_id


# --- numbers --------------------------------------------------------------------------------


def share(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


def rate(count: int, days: float) -> float | None:
    return round(count / days, 2) if days > 0 else None


def distribution(
    counts: Mapping[str, int], labels: Mapping[str, str], order: Iterable[str] | None = None
) -> Distribution:
    """Every key in ``order`` is listed (0 if absent); other keys follow by count."""
    total = sum(counts.values())
    keys = list(order) if order is not None else []
    keys += sorted((k for k in counts if k not in keys), key=lambda k: (-counts[k], k))
    return Distribution(
        total=total,
        items=[
            CountItem(
                key=k,
                label=labels.get(k, k),
                count=counts.get(k, 0),
                share=share(counts.get(k, 0), total),
            )
            for k in keys
        ],
    )


def percentiles(values: list[float]) -> tuple[float | None, float | None]:
    """(median, p90) with linear interpolation (same as SQL percentile_cont)."""
    if not values:
        return None, None
    if len(values) == 1:
        return round(values[0], 1), round(values[0], 1)
    p90 = statistics.quantiles(values, n=10, method="inclusive")[8]
    return round(statistics.median(values), 1), round(p90, 1)


# --- in-scope stays ------------------------------------------------------------------------


@dataclass(frozen=True)
class StayFrame:
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    admission: datetime
    discharge: datetime | None
    lower: datetime  # exposure start
    cutoff: datetime  # data / exposure end (inclusive)


@dataclass(frozen=True)
class Frame:
    scope: Scope
    stays: list[StayFrame]
    buckets: int

    @property
    def exposure_seconds(self) -> float:
        return sum((s.cutoff - s.lower).total_seconds() for s in self.stays)

    @property
    def exposure_days(self) -> float:
        return self.exposure_seconds / 86400

    def info(self) -> ScopeInfo:
        s = self.scope
        meta = SOURCE_META[s.dataset]
        return ScopeInfo(
            source=s.source,
            source_label=meta["label"],
            simulated=meta["simulated"],
            window=s.window,
            mode=s.mode,
            description=s.describe(),
            horizon_hours=None if s.horizon is None else int(s.horizon.total_seconds() // 3600),
            window_start=s.start,
            window_end=s.end,
            stays_included=len(self.stays),
            exposure_stay_days=round(self.exposure_days, 2),
            as_of=s.as_of,
            generated_at=s.generated_at,
            replay_analysis_computed_at=replay_computed_at(s.dataset) if s.is_replay else None,
        )

    # --- buckets -------------------------------------------------------------------------

    def origin(self, stay: StayFrame) -> datetime:
        if self.scope.is_replay:
            return stay.admission
        assert self.scope.start is not None
        return self.scope.start

    def bucket_of(self, stay: StayFrame, t: datetime) -> int:
        offset = (t - self.origin(stay)).total_seconds()
        idx = math.floor(max(0.0, offset) / self.scope.bucket.total_seconds())
        return min(idx, self.buckets - 1)

    def open_ended(self) -> bool:
        if not self.scope.is_replay or not self.stays:
            return False
        longest = max(s.cutoff - s.admission for s in self.stays)
        return longest > self.scope.bucket * self.buckets

    def bucket_exposure_hours(self) -> list[float]:
        size = self.scope.bucket.total_seconds()
        out = [0.0] * self.buckets
        for s in self.stays:
            o = self.origin(s)
            a = (s.lower - o).total_seconds()
            b = (s.cutoff - o).total_seconds()
            for i in range(self.buckets):
                lo = i * size
                hi = math.inf if i == self.buckets - 1 else (i + 1) * size
                out[i] += max(0.0, min(b, hi) - max(a, lo))
        return [round(x / 3600, 2) for x in out]

    def bucket_label(self, i: int) -> str:
        size = self.scope.bucket
        if self.scope.is_replay:
            start = size * i
            if size >= timedelta(days=1):
                return f"Day {int(start / timedelta(days=1)) + 1}"
            hours, rem = divmod(int(start.total_seconds()), 3600)
            return f"T+{hours}h" if rem == 0 else f"T+{hours}h{rem // 60:02d}"
        assert self.scope.start is not None
        t = self.scope.start + size * i
        return t.strftime("%d %b %H:%M") if size >= timedelta(hours=12) else t.strftime("%H:%M")


def build_frame(session: Session, scope: Scope) -> Frame:
    rows = (
        session.execute(
            select(IcuStay.id, IcuStay.patient_id, IcuStay.admission_time, IcuStay.discharge_time)
            .where(*scope.stay_filter())
            .order_by(IcuStay.admission_time, IcuStay.id)
            .limit(MAX_STAYS + 1)
        )
        .tuples()
        .all()
    )
    if len(rows) > MAX_STAYS:
        raise InvalidRequestError(
            f"Too many stays to analyse in one request (> {MAX_STAYS}); choose a shorter window."
        )
    stays = []
    for sid, pid, adm, dis in rows:
        bounds = scope.stay_bounds(adm, dis)
        if bounds is not None:
            stays.append(StayFrame(sid, pid, adm, dis, bounds[0], bounds[1]))
    longest = max((s.cutoff - s.admission for s in stays), default=timedelta(0))
    return Frame(scope=scope, stays=stays, buckets=min(bucket_count(scope, longest), MAX_BUCKETS))


def studies_for(session: Session, frame: Frame) -> dict[uuid.UUID, StayStudy]:
    """Per-stay studies for the in-scope stays (cached for replay sources)."""
    scope = frame.scope
    if scope.is_replay:
        wanted = {s.stay_id for s in frame.stays}
        return {
            st.stay_id: st for st in replay_studies(session, scope.dataset) if st.stay_id in wanted
        }
    rows = [(s.stay_id, s.admission, s.discharge) for s in frame.stays]
    return {
        st.stay_id: st for st in study_stays(session, scope.dataset, rows, end_for_active=scope.end)
    }


def in_scope(frame: Frame, stay: StayFrame, t: datetime) -> bool:
    """Whether an instant (availability, checkpoint, raise) lies inside the scope."""
    if t > stay.cutoff:
        return False
    if not frame.scope.is_replay:
        assert frame.scope.start is not None
        return t > frame.scope.start
    return True
