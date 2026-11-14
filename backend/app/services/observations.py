"""Observation retrieval and latest-per-type aggregation."""

import uuid
from datetime import datetime

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.core.errors import InvalidRequestError
from app.models import Observation
from app.models.enums import ObservationType
from app.schemas.clinical import LatestObservationsResponse, ObservationRead
from app.schemas.common import Page, PaginationParams, SortOrder
from app.services.pagination import paginate_scalars
from app.services.patients import get_patient_or_404, get_stay_or_404


def _available_at() -> ColumnElement[datetime]:
    """When an observation became available (see Observation.available_at_expression)."""
    expr: ColumnElement[datetime] = Observation.available_at_expression()
    return expr


def list_stay_observations(
    session: Session,
    stay_id: uuid.UUID,
    params: PaginationParams,
    *,
    observation_types: list[ObservationType] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    sort_order: SortOrder = "asc",
) -> Page[ObservationRead]:
    """Observations of one stay, filtered on ``charted_at`` within ``[start, end)``."""
    if start is not None and end is not None and start >= end:
        raise InvalidRequestError(
            "'start' must be earlier than 'end'.",
            details={"start": start.isoformat(), "end": end.isoformat()},
        )
    get_stay_or_404(session, stay_id)

    stmt = select(Observation).where(Observation.icu_stay_id == stay_id)
    if observation_types:
        stmt = stmt.where(Observation.observation_type.in_(observation_types))
    if start is not None:
        stmt = stmt.where(Observation.charted_at >= start)
    if end is not None:
        stmt = stmt.where(Observation.charted_at < end)

    charted = Observation.charted_at.asc() if sort_order == "asc" else Observation.charted_at.desc()
    stmt = stmt.order_by(charted, Observation.id)

    items, total = paginate_scalars(session, stmt, params)
    return Page.build(
        [ObservationRead.model_validate(o) for o in items], total=total, params=params
    )


def get_latest_observations(
    session: Session, patient_id: uuid.UUID, *, as_of: datetime | None = None
) -> LatestObservationsResponse:
    """Latest observation (by ``charted_at``) for every supported type.

    With ``as_of``, only observations that were *available* at that time are
    considered (``recorded_at``, falling back to ``charted_at``). This keeps
    historical replay honest: a value charted earlier but entered later is not
    visible before it was entered.
    """
    get_patient_or_404(session, patient_id)

    stmt = (
        select(Observation)
        .where(Observation.patient_id == patient_id)
        .distinct(Observation.observation_type)
        .order_by(
            Observation.observation_type,
            Observation.charted_at.desc(),
            Observation.recorded_at.desc().nulls_last(),
            Observation.id,
        )
    )
    if as_of is not None:
        stmt = stmt.where(_available_at() <= as_of)

    latest = {o.observation_type: o for o in session.scalars(stmt)}
    return LatestObservationsResponse(
        patient_id=patient_id,
        as_of=as_of,
        observations={
            t: ObservationRead.model_validate(latest[t]) if t in latest else None
            for t in ObservationType
        },
    )
