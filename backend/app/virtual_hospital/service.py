"""Read-only Virtual Hospital views (live snapshots of simulated FHIR-fed stays).

Live snapshots reuse the replay snapshot builder with a window that ends *now* (or at
discharge), so the availability rule — including MedSignal's own receipt time — the
masking and the data-quality assessment are exactly those of historical replay.
"""

import math
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.fhir.status import FeedStatus, feed_status
from app.models import IcuStay, Observation, Patient
from app.models.enums import SourceDataset
from app.replay.service import build_snapshot
from app.replay.timeline import get_live_window
from app.virtual_hospital.schemas import LiveSnapshot, VirtualStay

VH = SourceDataset.VIRTUAL_HOSPITAL
MAX_STAYS = 50


def get_feed_status(session: Session, settings: Settings) -> FeedStatus:
    return feed_status(session, settings.fhir_source_system)


def list_stays(session: Session, now: datetime | None = None) -> list[VirtualStay]:
    """Virtual Hospital stays, active first (bounded; constant number of queries)."""
    now = now or datetime.now(UTC)
    rows = session.execute(
        select(IcuStay, Patient.display_identifier)
        .join(Patient, Patient.id == IcuStay.patient_id)
        .where(IcuStay.source_dataset == VH)
        .order_by(
            IcuStay.discharge_time.is_not(None),
            Patient.display_identifier,
            IcuStay.admission_time,
            IcuStay.id,
        )
        .limit(MAX_STAYS)
    ).all()
    ids = [stay.id for stay, _ in rows]
    available = Observation.available_at_expression()
    stats = (
        {
            sid: (int(n), last)
            for sid, n, last in session.execute(
                select(Observation.icu_stay_id, func.count(), func.max(available))
                .where(Observation.icu_stay_id.in_(ids), available <= now)
                .group_by(Observation.icu_stay_id)
            ).all()
        }
        if ids
        else {}
    )
    out = []
    for stay, display in rows:
        end = stay.discharge_time or now
        n, last = stats.get(stay.id, (0, None))
        out.append(
            VirtualStay(
                stay_id=stay.id,
                patient_id=stay.patient_id,
                patient_display_identifier=display,
                stay_label=stay.admission_identifier,
                unit_name=stay.unit_name,
                is_active=stay.discharge_time is None,
                elapsed_seconds=max(0, math.floor((end - stay.admission_time).total_seconds())),
                available_observation_count=n,
                seconds_since_last_observation=None
                if last is None
                else max(0, math.floor((now - last).total_seconds())),
            )
        )
    return out


def get_live_snapshot(
    session: Session, stay_id: uuid.UUID, *, since: int | None = None, now: datetime | None = None
) -> LiveSnapshot:
    now = now or datetime.now(UTC)
    window = get_live_window(session, stay_id, now, source_dataset=VH)
    t = window.duration_seconds
    if since is not None:
        since = min(max(since, 0), t)
    snapshot = build_snapshot(session, window, t, since=since)
    active = window.discharge == now
    return LiveSnapshot(**snapshot.model_dump(), as_of=now, is_active=active)
