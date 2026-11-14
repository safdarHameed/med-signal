"""Replay service: stay listing, metadata, snapshots and timeline events."""

import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import String, cast, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app.alert_engine.replay import alerts_at, stay_timeline
from app.alert_engine.schemas import ReplayAlerts
from app.core.errors import InvalidRequestError
from app.data_quality.config import DEFAULT_PROFILE
from app.data_quality.engine import assess
from app.data_quality.loader import load_for_stay
from app.data_quality.schemas import DataQualityAssessment
from app.models import IcuStay, Observation, Patient, TreatmentEvent
from app.models.enums import SourceDataset
from app.replay import queries as q
from app.replay.schemas import (
    DensityBucket,
    LatestValue,
    ObservationSeries,
    OutOfStayCounts,
    ReplayEvent,
    ReplayMetadata,
    ReplayObservation,
    ReplaySnapshot,
    ReplayStaySummary,
    ReplayTreatmentSegment,
    StayPosition,
    TreatmentState,
)
from app.replay.timeline import ReplayWindow, get_window
from app.schemas.common import Page, PaginationParams
from app.services.pagination import count_rows, escape_like

NEW_OBSERVATION_LIMIT = 100
SEGMENT_LIMIT = 500
DENSITY_BUCKET_SECONDS = 3600

EventScope = Literal["replay", "after_discharge"]


# --- Mapping ---------------------------------------------------------------------------


def _observation(window: ReplayWindow, o: Observation) -> ReplayObservation:
    # = Observation.available_at_expression()
    available = max(o.charted_at, o.recorded_at or o.charted_at, o.received_at or o.charted_at)
    return ReplayObservation(
        id=o.id,
        observation_type=o.observation_type,
        measurement_method=o.measurement_method,
        value=o.numeric_value,
        unit=o.unit,
        normalized_value=o.normalized_value,
        normalized_unit=o.normalized_unit,
        charted_elapsed_seconds=window.elapsed_floor(o.charted_at),
        recorded_elapsed_seconds=None
        if o.recorded_at is None
        else window.elapsed_floor(o.recorded_at),
        available_elapsed_seconds=window.elapsed_available(available),
        stay_position=window.position(o.charted_at),
        source_dataset=o.source_dataset,
        source_item_identifier=o.source_item_identifier,
    )


def _segment(
    window: ReplayWindow, t: TreatmentEvent, reference: datetime | None, groups: dict[str, int]
) -> ReplayTreatmentSegment:
    """``reference``: replay instant; end time and status are hidden while still running."""
    available = max(t.start_time, t.recorded_at or t.start_time)  # = available_at_expression
    ongoing = reference is not None and (t.end_time is None or t.end_time > reference)
    return ReplayTreatmentSegment(
        id=t.id,
        medication_name=t.medication_name,
        order_group=groups.get(t.source_link_order_identifier or str(t.id), 0),
        rate=t.original_rate,
        rate_unit=t.original_unit,
        amount=None if ongoing else t.original_amount,  # amount is known when a segment ends
        amount_unit=t.original_amount_unit,
        start_elapsed_seconds=window.elapsed_floor(t.start_time),
        end_elapsed_seconds=None
        if ongoing or t.end_time is None
        else window.elapsed_floor(t.end_time),
        ongoing=ongoing,
        status=None if ongoing else t.status,
        administration_category=t.administration_category,
        available_elapsed_seconds=window.elapsed_available(available),
        stay_position=window.position(t.start_time),
        source_item_identifier=t.source_item_identifier,
    )


def _summary(window: ReplayWindow, obs_count: int, trt_count: int) -> ReplayStaySummary:
    return ReplayStaySummary(
        stay_id=window.stay_id,
        patient_id=window.patient_id,
        patient_display_identifier=window.patient_display_identifier,
        stay_label=window.stay_label,
        unit_name=window.unit_name,
        source_dataset=window.source_dataset,
        duration_seconds=window.duration_seconds,
        observation_count=obs_count,
        treatment_segment_count=trt_count,
    )


# --- Stays -----------------------------------------------------------------------------


def list_replayable_stays(
    session: Session,
    params: PaginationParams,
    *,
    source_dataset: SourceDataset | None = None,
    search: str | None = None,
) -> Page[ReplayStaySummary]:
    """Completed stays only (a replay needs a discharge boundary)."""
    stmt = (
        select(IcuStay, Patient.display_identifier)
        .join(Patient, Patient.id == IcuStay.patient_id)
        .where(IcuStay.discharge_time.is_not(None))
    )
    if source_dataset is not None:
        stmt = stmt.where(IcuStay.source_dataset == source_dataset)
    if search and search.strip():
        pattern = f"%{escape_like(search.strip())}%"
        stmt = stmt.where(
            or_(
                Patient.display_identifier.ilike(pattern, escape="\\"),
                IcuStay.admission_identifier.ilike(pattern, escape="\\"),
                IcuStay.unit_name.ilike(pattern, escape="\\"),
            )
        )
    total = count_rows(session, stmt)
    rows = session.execute(
        stmt.order_by(Patient.display_identifier, IcuStay.admission_time, IcuStay.id)
        .limit(params.page_size)
        .offset(params.offset)
    ).all()
    obs_counts, trt_counts = q.stay_counts(session, [s.id for s, _ in rows])
    items = []
    for stay, display in rows:
        window = ReplayWindow(
            stay_id=stay.id,
            patient_id=stay.patient_id,
            patient_display_identifier=display,
            stay_label=stay.admission_identifier,
            unit_name=stay.unit_name,
            source_dataset=stay.source_dataset,
            admission=stay.admission_time,
            discharge=stay.discharge_time,
        )
        items.append(_summary(window, obs_counts.get(stay.id, 0), trt_counts.get(stay.id, 0)))
    return Page.build(items, total=total, params=params)


def get_metadata(
    session: Session, stay_id: uuid.UUID, *, patient_id: uuid.UUID | None = None
) -> ReplayMetadata:
    window = get_window(session, stay_id, patient_id=patient_id)
    adm, dis = window.admission, window.discharge
    obs_av, trt_av = q.obs_available(), q.trt_available()

    series_rows = session.execute(
        select(Observation.observation_type, Observation.measurement_method, func.count())
        .where(Observation.icu_stay_id == stay_id)
        .group_by(Observation.observation_type, Observation.measurement_method)
        .order_by(Observation.observation_type, Observation.measurement_method)
    ).all()
    obs_stats = session.execute(
        select(
            func.count(),
            func.count().filter(Observation.charted_at < adm),
            func.count().filter(Observation.charted_at > dis),
            func.count().filter(obs_av > dis),
        ).where(Observation.icu_stay_id == stay_id)
    ).one()
    trt_stats = session.execute(
        select(
            func.count(),
            func.count().filter(TreatmentEvent.start_time < adm),
            func.count().filter(trt_av > dis),
        ).where(TreatmentEvent.icu_stay_id == stay_id)
    ).one()
    medications = list(
        session.scalars(
            select(TreatmentEvent.medication_name)
            .where(TreatmentEvent.icu_stay_id == stay_id)
            .distinct()
            .order_by(TreatmentEvent.medication_name)
        )
    )

    def buckets(model: Any, available: Any) -> dict[int, int]:
        elapsed = func.extract("epoch", func.greatest(available, adm) - adm)
        bucket = func.floor(elapsed / DENSITY_BUCKET_SECONDS)
        rows = session.execute(
            select(bucket, func.count())
            .where(model.icu_stay_id == stay_id, available <= dis)
            .group_by(bucket)
        ).all()
        return {int(b): int(n) for b, n in rows}

    obs_b, trt_b = buckets(Observation, obs_av), buckets(TreatmentEvent, trt_av)
    density = [
        DensityBucket(
            start_seconds=b * DENSITY_BUCKET_SECONDS,
            observations=obs_b.get(b, 0),
            treatment_segments=trt_b.get(b, 0),
        )
        for b in range(window.duration_seconds // DENSITY_BUCKET_SECONDS + 1)
    ]
    summary = _summary(window, int(obs_stats[0]), int(trt_stats[0]))
    return ReplayMetadata(
        **summary.model_dump(),
        series=[
            ObservationSeries(observation_type=t, measurement_method=m, count=n)
            for t, m, n in series_rows
        ],
        medications=medications,
        out_of_stay=OutOfStayCounts(
            observations_charted_before_admission=int(obs_stats[1]),
            observations_charted_after_discharge=int(obs_stats[2]),
            observations_available_after_discharge=int(obs_stats[3]),
            treatments_started_before_admission=int(trt_stats[1]),
            treatments_available_after_discharge=int(trt_stats[2]),
        ),
        bucket_seconds=DENSITY_BUCKET_SECONDS,
        availability_density=density,
    )


# --- Snapshot --------------------------------------------------------------------------


def get_snapshot(
    session: Session,
    stay_id: uuid.UUID,
    t: int,
    *,
    since: int | None = None,
    patient_id: uuid.UUID | None = None,
) -> ReplaySnapshot:
    """State of the stay as it was knowable at elapsed time ``t`` (deterministic)."""
    window = get_window(session, stay_id, patient_id=patient_id)
    return build_snapshot(session, window, t, since=since)


def build_snapshot(
    session: Session, window: ReplayWindow, t: int, *, since: int | None = None
) -> ReplaySnapshot:
    """Snapshot of ``window`` at elapsed ``t``. Shared by historical replay and the live
    Virtual Hospital view (whose window ends "now"), so both apply the same availability
    rule, masking and data-quality assessment."""
    stay_id = window.stay_id
    window.validate_elapsed(t, "t")
    if since is not None:
        window.validate_elapsed(since, "since")
        if since > t:
            raise InvalidRequestError("'since' must not be later than 't'.")
    upto = window.at(t)

    latest = q.latest_by_type_and_method(session, window, upto)
    obs_total = q.count_available_observations(session, window, upto)
    new_rows: list[Observation] = []
    new_total = 0
    if since is not None:
        rows, new_total = q.newly_available_observations(
            session, window, window.at(since), upto, NEW_OBSERVATION_LIMIT
        )
        new_rows = list(rows)
    segments, seg_total = q.available_treatment_segments(session, window, upto, SEGMENT_LIMIT)
    groups = q.order_groups(session, window, upto)
    mapped = [_segment(window, s, upto, groups) for s in segments]
    # Availability >= start time, so every available segment has started; it is active
    # if it is still running at the replay instant.
    active = sorted(
        (s for s in mapped if s.ongoing), key=lambda s: (s.medication_name, s.start_elapsed_seconds)
    )
    stay_counts = q.stay_counts(session, [stay_id])
    quality = assess_quality_at(session, window, upto)
    alerts = alerts_at(window, stay_timeline(session, window), t)

    return ReplaySnapshot(
        stay=_summary(window, stay_counts[0].get(stay_id, 0), stay_counts[1].get(stay_id, 0)),
        elapsed_seconds=t,
        is_end=t >= window.duration_seconds,
        available_observation_count=obs_total,
        available_treatment_segment_count=seg_total,
        latest=[
            LatestValue(
                observation_type=o.observation_type,
                measurement_method=o.measurement_method,
                observation=_observation(window, o),
                age_seconds=t - window.elapsed_floor(o.charted_at),
            )
            for o in latest
        ],
        since_seconds=since,
        new_observations=[_observation(window, o) for o in new_rows],
        new_observation_count=new_total,
        new_observations_truncated=new_total > len(new_rows),
        treatments=TreatmentState(
            active=active, segments=mapped, segments_truncated=seg_total > len(mapped)
        ),
        data_quality=quality,
        alerts=alerts,
    )


def assess_quality_at(
    session: Session, window: ReplayWindow, upto: datetime
) -> DataQualityAssessment:
    """Data quality at a replay instant from observations available by then (only)."""
    observations = load_for_stay(session, window.stay_id, upto, DEFAULT_PROFILE)
    return assess(observations, upto, window.admission, profile=DEFAULT_PROFILE)


def get_alerts(
    session: Session, stay_id: uuid.UUID, t: int, *, patient_id: uuid.UUID | None = None
) -> ReplayAlerts:
    """Alerts as they would have existed at elapsed time ``t`` (reconstructed)."""
    window = get_window(session, stay_id, patient_id=patient_id)
    window.validate_elapsed(t, "t")
    return alerts_at(window, stay_timeline(session, window), t)


def get_quality(
    session: Session, stay_id: uuid.UUID, t: int, *, patient_id: uuid.UUID | None = None
) -> DataQualityAssessment:
    window = get_window(session, stay_id, patient_id=patient_id)
    window.validate_elapsed(t, "t")
    return assess_quality_at(session, window, window.at(t))


# --- Timeline events -----------------------------------------------------------------


def list_events(
    session: Session,
    stay_id: uuid.UUID,
    params: PaginationParams,
    *,
    from_t: int = 0,
    to_t: int | None = None,
    scope: EventScope = "replay",
    kinds: set[str] | None = None,
    patient_id: uuid.UUID | None = None,
) -> Page[ReplayEvent]:
    """Observations and treatment segments ordered by effective availability.

    scope="replay": events visible within [from_t, to_t] (availability before admission
    is treated as t=0). Running segments are masked relative to ``to_t``.
    scope="after_discharge": events that only become available after discharge and are
    therefore never part of a snapshot (out-of-stay reporting).
    """
    window = get_window(session, stay_id, patient_id=patient_id)
    to_t = window.duration_seconds if to_t is None else to_t
    window.validate_elapsed(from_t, "from_t")
    window.validate_elapsed(to_t, "to_t")
    if from_t > to_t:
        raise InvalidRequestError("'from_t' must not be later than 'to_t'.")
    kinds = kinds or {"observation", "treatment_segment"}
    adm = window.admission

    obs_av = func.greatest(q.obs_available(), adm)
    trt_av = func.greatest(q.trt_available(), adm)
    parts = []
    if "observation" in kinds:
        cond = (
            [q.obs_available() > window.discharge]
            if scope == "after_discharge"
            else [obs_av >= window.at(from_t), obs_av <= window.at(to_t)]
        )
        parts.append(
            select(
                literal("observation").label("kind"),
                Observation.id.label("id"),
                obs_av.label("available"),
                Observation.charted_at.label("t1"),
                cast(Observation.observation_type, String).label("k2"),
                cast(Observation.measurement_method, String).label("k3"),
            ).where(Observation.icu_stay_id == stay_id, *cond)
        )
    if "treatment_segment" in kinds:
        cond = (
            [q.trt_available() > window.discharge]
            if scope == "after_discharge"
            else [trt_av >= window.at(from_t), trt_av <= window.at(to_t)]
        )
        parts.append(
            select(
                literal("treatment_segment").label("kind"),
                TreatmentEvent.id.label("id"),
                trt_av.label("available"),
                TreatmentEvent.start_time.label("t1"),
                TreatmentEvent.medication_name.label("k2"),
                literal("").label("k3"),
            ).where(TreatmentEvent.icu_stay_id == stay_id, *cond)
        )
    events = union_all(*parts).subquery("events") if len(parts) > 1 else parts[0].subquery()
    total = session.scalar(select(func.count()).select_from(events)) or 0
    page_rows = session.execute(
        select(events.c.kind, events.c.id)
        .order_by(
            events.c.available, events.c.t1, events.c.kind, events.c.k2, events.c.k3, events.c.id
        )
        .limit(params.page_size)
        .offset(params.offset)
    ).all()

    obs_ids = [r.id for r in page_rows if r.kind == "observation"]
    trt_ids = [r.id for r in page_rows if r.kind == "treatment_segment"]
    obs_by_id = (
        {o.id: o for o in session.scalars(select(Observation).where(Observation.id.in_(obs_ids)))}
        if obs_ids
        else {}
    )
    trt_by_id = (
        {
            t.id: t
            for t in session.scalars(select(TreatmentEvent).where(TreatmentEvent.id.in_(trt_ids)))
        }
        if trt_ids
        else {}
    )
    reference = None if scope == "after_discharge" else window.at(to_t)
    groups = q.order_groups(session, window, reference or window.discharge) if trt_ids else {}

    items: list[ReplayEvent] = []
    for r in page_rows:
        if r.kind == "observation":
            o = _observation(window, obs_by_id[r.id])
            items.append(
                ReplayEvent(
                    kind="observation",
                    available_elapsed_seconds=o.available_elapsed_seconds,
                    observation=o,
                )
            )
        else:
            s = _segment(window, trt_by_id[r.id], reference, groups)
            items.append(
                ReplayEvent(
                    kind="treatment_segment",
                    available_elapsed_seconds=s.available_elapsed_seconds,
                    treatment_segment=s,
                )
            )
    return Page.build(items, total=total, params=params)


__all__ = [
    "StayPosition",
    "get_metadata",
    "get_snapshot",
    "list_events",
    "list_replayable_stays",
]
