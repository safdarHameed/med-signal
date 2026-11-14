"""Indexed, stay-bounded queries used by replay. Every availability filter goes through
the model expressions (``Observation.available_at_expression`` /
``TreatmentEvent.available_at_expression``); stored timestamps are only read.

Deterministic ordering: ties are broken by charted/start time, type/medication,
method and finally the primary key, so identical requests return identical results.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.orm import Session

from app.models import Observation, TreatmentEvent
from app.replay.timeline import ReplayWindow


def obs_available() -> ColumnElement[datetime]:
    expr: ColumnElement[datetime] = Observation.available_at_expression()
    return expr


def trt_available() -> ColumnElement[datetime]:
    expr: ColumnElement[datetime] = TreatmentEvent.available_at_expression()
    return expr


OBS_ORDER = (
    Observation.charted_at,
    Observation.observation_type,
    Observation.measurement_method,
    Observation.id,
)


def _obs_in_stay(window: ReplayWindow) -> Select[tuple[Observation]]:
    return select(Observation).where(Observation.icu_stay_id == window.stay_id)


def latest_by_type_and_method(
    session: Session, window: ReplayWindow, upto: datetime
) -> Sequence[Observation]:
    """Latest available observation per (type, method): methods are never merged."""
    stmt = (
        _obs_in_stay(window)
        .where(obs_available() <= upto)
        .distinct(Observation.observation_type, Observation.measurement_method)
        .order_by(
            Observation.observation_type,
            Observation.measurement_method,
            Observation.charted_at.desc(),
            Observation.recorded_at.desc().nulls_last(),
            Observation.id,
        )
    )
    return session.scalars(stmt).all()


def count_available_observations(session: Session, window: ReplayWindow, upto: datetime) -> int:
    stmt = select(func.count()).where(
        Observation.icu_stay_id == window.stay_id, obs_available() <= upto
    )
    return session.scalar(stmt) or 0


def newly_available_observations(
    session: Session, window: ReplayWindow, after: datetime, upto: datetime, limit: int
) -> tuple[Sequence[Observation], int]:
    cond = and_(
        Observation.icu_stay_id == window.stay_id,
        obs_available() > after,
        obs_available() <= upto,
    )
    total = session.scalar(select(func.count()).where(cond)) or 0
    rows = session.scalars(
        select(Observation).where(cond).order_by(obs_available(), *OBS_ORDER).limit(limit)
    ).all()
    return rows, total


def available_treatment_segments(
    session: Session, window: ReplayWindow, upto: datetime, limit: int
) -> tuple[Sequence[TreatmentEvent], int]:
    cond = and_(TreatmentEvent.icu_stay_id == window.stay_id, trt_available() <= upto)
    total = session.scalar(select(func.count()).where(cond)) or 0
    rows = session.scalars(
        select(TreatmentEvent)
        .where(cond)
        .order_by(
            TreatmentEvent.start_time.desc(), TreatmentEvent.medication_name, TreatmentEvent.id
        )
        .limit(limit)
    ).all()
    return rows, total


def order_groups(session: Session, window: ReplayWindow, upto: datetime) -> dict[str, int]:
    """Number order groups (rate-change chains) among segments available by ``upto``.

    Groups are ranked by their first available start time, then by key, so numbering
    never depends on data that is not yet available.
    """
    rows = session.execute(
        select(
            TreatmentEvent.source_link_order_identifier,
            TreatmentEvent.id,
            TreatmentEvent.start_time,
        ).where(TreatmentEvent.icu_stay_id == window.stay_id, trt_available() <= upto)
    ).all()
    first_start: dict[str, datetime] = {}
    for link, seg_id, start in rows:
        k = link or str(seg_id)
        if k not in first_start or start < first_start[k]:
            first_start[k] = start
    ranked = sorted(first_start.items(), key=lambda kv: (kv[1], kv[0]))
    return {k: i for i, (k, _) in enumerate(ranked, start=1)}


def stay_counts(session: Session, stay_ids: Sequence[Any]) -> tuple[dict[Any, int], dict[Any, int]]:
    """Observation and treatment counts for several stays in two grouped queries."""
    if not stay_ids:
        return {}, {}
    obs = dict(
        session.execute(
            select(Observation.icu_stay_id, func.count())
            .where(Observation.icu_stay_id.in_(stay_ids))
            .group_by(Observation.icu_stay_id)
        )
        .tuples()
        .all()
    )
    trt = dict(
        session.execute(
            select(TreatmentEvent.icu_stay_id, func.count())
            .where(TreatmentEvent.icu_stay_id.in_(stay_ids))
            .group_by(TreatmentEvent.icu_stay_id)
        )
        .tuples()
        .all()
    )
    return obs, trt
