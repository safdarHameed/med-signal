"""Alerts at a replay time: on-demand reconstruction (no event store).

Decision: replay alerts are *computed*, never read from the persisted ``alerts`` table.
The timeline is a pure function of the stay's observations and their availability, so
the alerts at T are reconstructed exactly from data available at T. Persisted lifecycle
state (acknowledged, resolved), which only exists for live Virtual Hospital alerts, can
therefore never leak backwards into a historical view. A per-stay in-memory cache keyed
by the stay's data version keeps repeated playback steps cheap.
"""

import hashlib
import math
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alert_engine.clinical import Match
from app.alert_engine.episodes import Episode
from app.alert_engine.priority import review_order
from app.alert_engine.schemas import (
    ReplayAlert,
    ReplayAlertFinding,
    ReplayAlertObservation,
    ReplayAlerts,
)
from app.alert_engine.timeline import Timeline, cached_timeline
from app.data_quality.types import ObsView
from app.models import Observation
from app.models.enums import AlertCategory
from app.replay.timeline import ReplayWindow

RECENTLY_CLEARED = timedelta(hours=6)
MAX_LISTED = 50


def stay_timeline(session: Session, window: ReplayWindow) -> Timeline:
    """Timeline of a stay up to its window end (discharge, or now for live views).

    One aggregate query identifies the cached timeline; the stay's observations are only
    loaded when it has to be built.
    """
    stay_id, end = window.stay_id, window.discharge
    *version, available_count = session.execute(
        select(
            func.count(),
            func.max(Observation.created_at),
            func.max(Observation.received_at),
            func.count().filter(Observation.available_at_expression() <= end),
        ).where(Observation.icu_stay_id == stay_id)
    ).one()

    def load() -> list[ObsView]:
        return [
            ObsView.from_model(o)
            for o in session.scalars(select(Observation).where(Observation.icu_stay_id == stay_id))
        ]

    return cached_timeline(
        stay_id, tuple(version), int(available_count), load, window.admission, end
    )


def episode_id(ep: Episode) -> str:
    return hashlib.sha256(ep.key.encode()).hexdigest()[:16]


def replay_alert(window: ReplayWindow, ep: Episode, upto: datetime) -> ReplayAlert:
    m: Match = ep.at(upto)
    ev = m.evidence
    assert ep.raised_at is not None
    cleared = ep.cleared_at if ep.cleared_at is not None and ep.cleared_at <= upto else None
    return ReplayAlert(
        episode_id=episode_id(ep),
        rule_id=m.rule_id,
        rule_version=m.rule_version,
        category=m.category,
        priority=m.priority,
        evidence_state=m.evidence_state,
        title=m.title,
        summary=m.summary,
        scope_observation_type=m.scope_type,
        scope_measurement_method=m.scope_method,
        state="ACTIVE" if cleared is None else "CLEARED",
        condition_onset_elapsed_seconds=window.elapsed_floor(ep.opened_at),
        raised_elapsed_seconds=window.elapsed_floor(ep.raised_at),
        cleared_elapsed_seconds=None if cleared is None else window.elapsed_floor(cleared),
        condition=ev.get("condition"),
        observations=[
            ReplayAlertObservation(
                id=o["id"],
                observation_type=o["observation_type"],
                measurement_method=o["measurement_method"],
                value=o["value"],
                unit=o["unit"],
                canonical_value=o["canonical_value"],
                charted_elapsed_seconds=window.elapsed_floor(o["charted_at"]),
                available_elapsed_seconds=max(
                    0, math.ceil((o["available_at"] - window.admission).total_seconds())
                ),
                source_dataset=o["source_dataset"],
            )
            for o in ev.get("observations", [])
        ],
        quality_findings=[ReplayAlertFinding(**f) for f in ev.get("quality_findings", [])],
        evidence_notes=list(ev.get("evidence_notes", [])),
    )


def alerts_at(window: ReplayWindow, timeline: Timeline, t: int) -> ReplayAlerts:
    """Alerts that existed at elapsed time ``t`` (only episodes raised by then)."""
    upto = window.at(t)
    active: list[Episode] = []
    cleared: list[Episode] = []
    counts = {"pending": 0, "suppressed": 0}
    for ep in timeline.episodes:
        if ep.opened_at > upto:
            continue
        cleared_by_t = ep.cleared_at is not None and ep.cleared_at <= upto
        if ep.raised_at is None or ep.raised_at > upto:
            counts["suppressed" if cleared_by_t else "pending"] += 1
            continue
        cat = (
            "clinical"
            if ep.onset.category == AlertCategory.CLINICAL_OBSERVATION
            else "verification"
        )
        state = "cleared" if cleared_by_t else "active"
        counts[f"{cat}_{state}"] = counts.get(f"{cat}_{state}", 0) + 1
        if not cleared_by_t:
            active.append(ep)
        elif ep.cleared_at is not None and ep.cleared_at > upto - RECENTLY_CLEARED:
            cleared.append(ep)

    def order(ep: Episode) -> tuple[object, ...]:
        m = ep.at(upto)
        return (*review_order(m.priority, m.category), -ep.opened_at.timestamp(), ep.key)

    active.sort(key=order)
    cleared.sort(key=lambda e: (-(e.cleared_at or upto).timestamp(), e.key))
    return ReplayAlerts(
        evaluated_elapsed_seconds=t,
        active=[replay_alert(window, e, upto) for e in active[:MAX_LISTED]],
        recently_cleared=[replay_alert(window, e, upto) for e in cleared[:MAX_LISTED]],
        counts=dict(sorted(counts.items())),
    )
