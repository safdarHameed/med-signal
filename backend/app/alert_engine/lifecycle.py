"""Persisted alert lifecycle (live Virtual Hospital feed only).

``sync_live_alerts`` materializes the episodes of each Virtual Hospital stay (computed
by the same timeline as replay, up to now or discharge) into the existing ``alerts``
table, idempotently:

* new raised episode            -> Alert (status NEW) + CREATED event; a recurrence
                                   references the previous alert of the same rule/scope
* episode still active          -> evidence / last-met time updated in place (an
                                   ``evidence.updates`` history is kept; no new alert)
* episode cleared               -> ``condition_cleared_at`` set + CONDITION_CLEARED event;
                                   the status is NOT changed (an acknowledged alert never
                                   resolves itself)
* nothing is deleted.

Lifecycle transitions (human actions; recorded as events):
  NEW -> ACKNOWLEDGED, NEW -> RESOLVED, ACKNOWLEDGED -> RESOLVED.
  Engine alerts may be resolved only after their condition has cleared.
  RESOLVED and DISMISSED are terminal; anything else is a 409 conflict.

Historical MIMIC data is never persisted as alerts (its alerts are reconstructed on
demand in replay), so MIMIC statistics never contain simulated alerts.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.alert_engine.config import CLINICAL_RULES_BY_ID, RULESET_VERSION, VERIFICATION_RULES_BY_ID
from app.alert_engine.episodes import Episode
from app.alert_engine.replay import stay_timeline
from app.alert_engine.schemas import DISCLAIMER, jsonable
from app.core.errors import ConflictError, NotFoundError
from app.models import Alert, AlertEvent, IcuStay
from app.models.enums import (
    AlertCategory,
    AlertEventType,
    AlertStatus,
    AlertType,
    SourceDataset,
)
from app.replay.timeline import get_live_window

ENGINE_ACTOR = "alert-engine"
# There is no authentication yet; human actions are attributed to this placeholder.
HUMAN_ACTOR = "demo-user (unauthenticated prototype)"
LIVE_SOURCES = frozenset({SourceDataset.VIRTUAL_HOSPITAL})


@dataclass
class SyncSummary:
    stays: int = 0
    created: int = 0
    updated: int = 0
    cleared: int = 0
    recurrences: int = 0
    by_rule: dict[str, int] = field(default_factory=dict)


def _alert_type(ep: Episode) -> AlertType:
    if ep.onset.category == AlertCategory.CLINICAL_OBSERVATION:
        return AlertType.OBSERVATION_REVIEW
    if ep.onset.rule_id in {"DV-STALE", "DV-MISSING"}:
        return AlertType.OBSERVATION_UPDATE_REQUIRED
    return AlertType.MEASUREMENT_VERIFICATION


def _explanation(ep: Episode) -> str:
    m = ep.latest
    rule = CLINICAL_RULES_BY_ID.get(m.rule_id) or VERIFICATION_RULES_BY_ID.get(m.rule_id)
    parts = [rule.explanation] if rule is not None and rule.explanation else []
    parts += list(m.evidence.get("evidence_notes", []))
    parts.append(DISCLAIMER)
    return " ".join(p for p in parts if p)


def _evidence(ep: Episode, now: datetime) -> dict[str, Any]:
    updates = [
        {
            "at": u.at,
            "evidence_state": u.match.evidence_state.value,
            "observation_ids": list(u.match.observation_ids),
        }
        for u in ep.updates
        if u.at <= now
    ]
    evidence: dict[str, Any] = jsonable(
        {
            "condition_onset": ep.opened_at,
            "raised_at": ep.raised_at,
            "onset": ep.onset.evidence,
            "latest": ep.at(now).evidence,
            "updates": updates,
            "ruleset_version": RULESET_VERSION,
        }
    )
    return evidence


def _event(alert: Alert, kind: AlertEventType, at: datetime, text: str, **meta: Any) -> None:
    alert.events.append(
        AlertEvent(event_type=kind, description=text, occurred_at=at, event_metadata=jsonable(meta))
    )


def sync_stay(session: Session, stay: IcuStay, now: datetime, summary: SyncSummary) -> None:
    window = get_live_window(session, stay.id, now, source_dataset=stay.source_dataset)
    timeline = stay_timeline(session, window)
    existing = {
        a.episode_key: a
        for a in session.scalars(
            select(Alert)
            .where(Alert.icu_stay_id == stay.id, Alert.episode_key.is_not(None))
            .options(selectinload(Alert.events))
        )
    }
    last_by_scope: dict[str, Alert] = {}
    for a in sorted(existing.values(), key=lambda a: a.triggered_at):
        last_by_scope["|".join((a.episode_key or "").split("|")[:3])] = a
    for ep in timeline.episodes:
        if ep.raised_at is None or ep.raised_at > window.discharge:
            continue
        m = ep.at(window.discharge)
        cleared = ep.cleared_at if ep.cleared_at is not None and ep.cleared_at <= now else None
        alert = existing.get(ep.key)
        if alert is None:
            scope = "|".join(ep.key.split("|")[:3])
            previous = last_by_scope.get(scope)
            alert = Alert(
                patient_id=stay.patient_id,
                icu_stay_id=stay.id,
                alert_type=_alert_type(ep),
                priority=m.priority,
                status=AlertStatus.NEW,
                title=m.title,
                description=m.summary,
                explanation=_explanation(ep),
                triggered_at=ep.raised_at,
                category=m.category,
                source_dataset=stay.source_dataset,
                rule_id=m.rule_id,
                rule_version=m.rule_version,
                episode_key=ep.key,
                evidence_state=m.evidence_state,
                evidence=_evidence(ep, now),
                condition_last_met_at=ep.last_met_at,
                condition_cleared_at=cleared,
            )
            session.add(alert)
            # occurred_at = when the engine would have raised it (data time); when this
            # process materialized it is kept in the metadata (and in created_at).
            _event(
                alert,
                AlertEventType.CREATED,
                ep.raised_at,
                f"Alert raised by the alert engine (rule {m.rule_id}, {RULESET_VERSION}).",
                actor=ENGINE_ACTOR,
                condition_onset=ep.opened_at,
                raised_at=ep.raised_at,
                recurrence_of=str(previous.id) if previous is not None else None,
                materialized_at=now,
            )
            summary.created += 1
            summary.recurrences += previous is not None
            summary.by_rule[m.rule_id] = summary.by_rule.get(m.rule_id, 0) + 1
            last_by_scope[scope] = alert
            if cleared is not None:
                _event(
                    alert,
                    AlertEventType.CONDITION_CLEARED,
                    cleared,
                    "Rule condition no longer met.",
                    actor=ENGINE_ACTOR,
                )
                summary.cleared += 1
            continue
        if alert.condition_cleared_at is None:
            alert.evidence_state = m.evidence_state
            alert.description = m.summary
            alert.explanation = _explanation(ep)
            alert.evidence = _evidence(ep, now)
            alert.condition_last_met_at = ep.last_met_at
            summary.updated += 1
            if cleared is not None:
                alert.condition_cleared_at = cleared
                _event(
                    alert,
                    AlertEventType.CONDITION_CLEARED,
                    cleared,
                    "Rule condition no longer met.",
                    actor=ENGINE_ACTOR,
                )
                summary.cleared += 1


def sync_live_alerts(
    session: Session,
    *,
    now: datetime | None = None,
    source: SourceDataset = SourceDataset.VIRTUAL_HOSPITAL,
) -> SyncSummary:
    if source not in LIVE_SOURCES:
        raise ValueError(f"alerts are persisted only for live sources, not {source}")
    now = now or datetime.now(UTC)
    summary = SyncSummary()
    stays = session.scalars(
        select(IcuStay)
        .where(IcuStay.source_dataset == source, IcuStay.admission_time <= now)
        .order_by(IcuStay.admission_time, IcuStay.id)
    ).all()
    for stay in stays:
        sync_stay(session, stay, now, summary)
        summary.stays += 1
    session.commit()
    return summary


# --- human lifecycle actions -------------------------------------------------------------


def _load(session: Session, alert_id: uuid.UUID) -> Alert:
    alert = session.scalar(
        select(Alert).where(Alert.id == alert_id).options(selectinload(Alert.events))
    )
    if alert is None:
        raise NotFoundError(f"Alert {alert_id} was not found.")
    return alert


def acknowledge(
    session: Session, alert_id: uuid.UUID, *, note: str | None = None, now: datetime | None = None
) -> Alert:
    alert = _load(session, alert_id)
    if alert.status != AlertStatus.NEW:
        raise ConflictError(
            f"Only NEW alerts can be acknowledged (this alert is {alert.status.value}).",
            details={"status": alert.status.value},
        )
    now = max(now or datetime.now(UTC), alert.triggered_at)
    alert.status = AlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = now
    _event(
        alert, AlertEventType.ACKNOWLEDGED, now, "Alert acknowledged.", actor=HUMAN_ACTOR, note=note
    )
    session.commit()
    return alert


def resolve(
    session: Session, alert_id: uuid.UUID, *, note: str | None = None, now: datetime | None = None
) -> Alert:
    alert = _load(session, alert_id)
    if alert.status not in (AlertStatus.NEW, AlertStatus.ACKNOWLEDGED):
        raise ConflictError(
            f"Alert is already {alert.status.value}; it cannot be resolved.",
            details={"status": alert.status.value},
        )
    if alert.rule_id is not None and alert.condition_cleared_at is None:
        raise ConflictError(
            "The rule condition is still met; acknowledge the alert instead. It can be "
            "resolved once the condition has cleared.",
            details={"condition_cleared_at": None},
        )
    now = max(now or datetime.now(UTC), alert.triggered_at)
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = now
    _event(alert, AlertEventType.RESOLVED, now, "Alert resolved.", actor=HUMAN_ACTOR, note=note)
    session.commit()
    return alert
