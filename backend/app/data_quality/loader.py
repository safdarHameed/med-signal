"""Bounded, availability-filtered loading of the observations an assessment needs.

For an instant ``at`` the engine needs (a) the latest available value per (type,
method) for freshness and (b) available values charted within the longest assessment
window. Both queries filter on ``Observation.available_at_expression() <= at``; nothing
later is ever read, so an earlier assessment cannot depend on future data.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_quality.config import MonitoringProfile
from app.data_quality.types import ObsView
from app.models import Observation


def longest_window_min(profile: MonitoringProfile) -> int:
    return max(profile.review_window_min, *profile.completeness_window_min.values())


def load_for_stay(
    session: Session, stay_id: uuid.UUID, at: datetime, profile: MonitoringProfile
) -> list[ObsView]:
    available = Observation.available_at_expression() <= at
    in_stay = Observation.icu_stay_id == stay_id
    latest = session.scalars(
        select(Observation)
        .where(in_stay, available)
        .distinct(Observation.observation_type, Observation.measurement_method)
        .order_by(
            Observation.observation_type,
            Observation.measurement_method,
            Observation.charted_at.desc(),
            Observation.recorded_at.desc().nulls_last(),
            Observation.id,
        )
    ).all()
    start = at - timedelta(minutes=longest_window_min(profile))
    recent = session.scalars(
        select(Observation).where(in_stay, available, Observation.charted_at > start)
    ).all()
    by_id = {o.id: o for o in [*latest, *recent]}
    return [ObsView.from_model(o) for o in sorted(by_id.values(), key=lambda o: str(o.id))]
