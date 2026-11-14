"""A. Data overview: what MedSignal received for one source, by SQL aggregation.

Inclusion: observations of in-scope stays, of the selected source, available inside the
scope (``Observation.available_at_expression() <= cutoff``; and ``> window start`` for
the live window). Nothing available later is counted.
"""

from collections import Counter
from typing import Any

from sqlalchemy import Integer, cast, distinct, extract, func, select
from sqlalchemy.orm import Session

from app.analytics.common import METHOD_LABEL, TYPE_LABEL, Frame, distribution, rate
from app.analytics.schemas import DataOverview, VolumeBucket
from app.models import IcuStay, Observation
from app.models.enums import MeasurementMethod, ObservationType

FEED_LABEL = {
    "mimic-iv-demo-2.2:chartevents": "MIMIC-IV Demo 2.2 · chartevents",
    "fhir:virtual-hospital": "Virtual Hospital · local FHIR server",
}


def _bucket(expr: Any, frame: Frame) -> Any:
    seconds = extract("epoch", expr - frame.scope.bucket_origin())
    return cast(func.floor(seconds / frame.scope.bucket.total_seconds()), Integer).label("bucket")


def build_overview(session: Session, frame: Frame) -> DataOverview:
    scope = frame.scope
    base = select().select_from(Observation).join(IcuStay, Observation.icu_stay_id == IcuStay.id)
    where = [*scope.stay_filter(), *scope.observation_filter()]

    totals = session.execute(
        base.add_columns(func.count(), func.count(distinct(Observation.icu_stay_id))).where(*where)
    ).one()
    observations, stays_with_obs = int(totals[0]), int(totals[1])

    later = session.execute(
        base.add_columns(func.count()).where(
            *scope.stay_filter(),
            Observation.icu_stay_id == IcuStay.id,
            Observation.source_dataset == scope.dataset,
            Observation.available_at_expression() > scope.sql_cutoff(),
        )
    ).scalar_one()

    def grouped(column: Any) -> dict[str, int]:
        rows = session.execute(
            base.add_columns(column, func.count()).where(*where).group_by(column)
        ).tuples()
        return {str(getattr(k, "value", k)): int(n) for k, n in rows}

    by_type = grouped(Observation.observation_type)
    by_method = grouped(Observation.measurement_method)
    by_feed = grouped(Observation.source)

    available = Observation.available_at_expression()
    by_avail: Counter[int] = Counter()
    by_charted: Counter[int] = Counter()
    for idx, n in session.execute(
        base.add_columns(b_avail := _bucket(available, frame), func.count())
        .where(*where)
        .group_by(b_avail)
    ).tuples():
        by_avail[min(max(int(idx), 0), frame.buckets - 1)] += int(n)
    before_origin = 0
    for idx, n in session.execute(
        base.add_columns(b_chart := _bucket(Observation.charted_at, frame), func.count())
        .where(*where)
        .group_by(b_chart)
    ).tuples():
        if int(idx) < 0:
            before_origin += int(n)
        else:
            by_charted[min(int(idx), frame.buckets - 1)] += int(n)

    exposure = frame.bucket_exposure_hours()
    open_ended = frame.open_ended()
    volume = [
        VolumeBucket(
            index=i,
            label=frame.bucket_label(i),
            start_offset_seconds=int((scope.bucket * i).total_seconds()),
            open_ended=open_ended and i == frame.buckets - 1,
            by_availability=by_avail.get(i, 0),
            by_charted_time=by_charted.get(i, 0),
            exposure_stay_hours=exposure[i],
        )
        for i in range(frame.buckets)
    ]

    notes = [
        "Counts use the replay availability rule: an observation is included once "
        "MedSignal could have seen it (the later of charted, recorded and received time).",
        "Volume by charted time shows when measurements were taken; volume by availability "
        "shows when MedSignal could first see them.",
    ]
    if scope.is_replay:
        notes.append(
            "Replay offsets are elapsed time since each stay's ICU admission; observations "
            "available before admission are counted in the first bucket."
        )
    else:
        notes.append(
            "SIMULATED data. When the simulation is (re)started it may publish a backlog of "
            "earlier charted values at once, which appears as a spike by availability."
        )
    return DataOverview(
        scope=frame.info(),
        patients=len({s.patient_id for s in frame.stays}),
        stays=len(frame.stays),
        stays_with_observations=stays_with_obs,
        observations=observations,
        excluded_available_after_cutoff=int(later),
        observations_per_stay_day=rate(observations, frame.exposure_days),
        by_type=distribution(
            by_type,
            {t.value: TYPE_LABEL[t] for t in ObservationType},
            [t.value for t in ObservationType],
        ),
        by_method=distribution(by_method, {m.value: METHOD_LABEL[m] for m in MeasurementMethod}),
        by_source_feed=distribution(by_feed, FEED_LABEL),
        volume=volume,
        bucket_minutes=int(scope.bucket.total_seconds() // 60),
        charted_before_origin=before_origin,
        notes=notes,
    )
