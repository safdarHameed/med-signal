"""C. Alert analytics, respecting each source's alert record.

* MIMIC-IV Demo (historical replay): alerts are **reconstructed** by the alert-engine
  timeline (as the replay view does); nothing is persisted, so there is no
  acknowledgement or resolution history and no lifecycle metric is computed. An alert
  counts when it was raised by the stay's cutoff; its evidence state and condition state
  are taken as of the cutoff.
* Virtual Hospital (simulated live feed): alerts are the **persisted** rows materialized
  by the live sync (``alert_engine.lifecycle``), with their human lifecycle events. An
  alert counts when ``triggered_at`` (when the engine raised it) lies inside the window.

Priority is the priority recorded when the alert was raised (persisted alerts keep the
priority set at materialization). Counts are alerts, never confirmed clinical events:
there is no ground truth to call any alert a true or false positive.
"""

import uuid
from collections import Counter
from typing import Any

from sqlalchemy import Integer, cast, extract, func, literal, select
from sqlalchemy.orm import Session

from app.alert_engine.config import RULESET_VERSION
from app.analytics.common import (
    CATEGORY_LABEL,
    EVIDENCE_LABEL,
    PRIORITY_LABEL,
    PRIORITY_ORDER,
    STATUS_LABEL,
    Frame,
    alert_rule_title,
    distribution,
    in_scope,
    percentiles,
    rate,
    share,
    studies_for,
)
from app.analytics.schemas import (
    AlertAnalytics,
    AlertTrendBucket,
    CountItem,
    DurationStats,
    Lifecycle,
    RuleCount,
)
from app.analytics.study import StayStudy
from app.models import Alert, AlertEvent, IcuStay
from app.models.enums import (
    AlertCategory,
    AlertEventType,
    AlertPriority,
    AlertStatus,
    EvidenceState,
)

CLIN = AlertCategory.CLINICAL_OBSERVATION
DV = AlertCategory.DATA_VERIFICATION
CONDITION_LABEL = {
    "ACTIVE": "Condition still met at the end of the scope",
    "CLEARED": "Condition cleared",
}


class _Tally:
    """Accumulates the per-alert facts both sources report."""

    def __init__(self, frame: Frame) -> None:
        self.frame = frame
        self.category: Counter[str] = Counter()
        self.priority: Counter[str] = Counter()
        self.cat_priority: Counter[tuple[str, str]] = Counter()
        self.evidence: Counter[str] = Counter()
        self.rule: Counter[str] = Counter()
        self.rule_category: dict[str, AlertCategory] = {}
        self.condition: Counter[str] = Counter()
        self.durations: list[float] = []
        self.stays: dict[str, set[uuid.UUID]] = {"any": set(), CLIN.value: set(), DV.value: set()}
        self.recurrences = 0
        self.recurrence_stays: set[uuid.UUID] = set()
        self.trend: list[Counter[str]] = [Counter() for _ in range(frame.buckets)]

    def add(
        self,
        *,
        stay_id: uuid.UUID,
        bucket: int,
        rule_id: str,
        category: AlertCategory,
        priority: AlertPriority,
        evidence: EvidenceState | None,
        cleared_minutes: float | None,
        recurrence: bool,
        n: int = 1,
    ) -> None:
        self.category[category.value] += n
        self.priority[priority.value] += n
        self.cat_priority[(category.value, priority.value)] += n
        if evidence is not None:
            self.evidence[evidence.value] += n
        self.rule[rule_id] += n
        self.rule_category[rule_id] = category
        self.condition["CLEARED" if cleared_minutes is not None else "ACTIVE"] += n
        if cleared_minutes is not None:
            self.durations += [cleared_minutes] * n
        self.stays["any"].add(stay_id)
        self.stays[category.value].add(stay_id)
        if recurrence:
            self.recurrences += n
            self.recurrence_stays.add(stay_id)
        self.trend[bucket][category.value] += n


def _durations(values: list[float]) -> DurationStats:
    med, p90 = percentiles(values)
    return DurationStats(count=len(values), median_minutes=med, p90_minutes=p90)


def _assemble(
    tally: _Tally,
    *,
    basis: Any,
    basis_explanation: str,
    suppressed: int | None,
    lifecycle: Lifecycle,
    notes: list[str],
) -> AlertAnalytics:
    frame = tally.frame
    total = sum(tally.category.values())
    days = frame.exposure_days
    exposure = frame.bucket_exposure_hours()
    open_ended = frame.open_ended()
    return AlertAnalytics(
        scope=frame.info(),
        basis=basis,
        basis_explanation=basis_explanation,
        ruleset_version=RULESET_VERSION,
        total=total,
        per_stay_day=rate(total, days),
        by_category=distribution(
            tally.category,
            {c.value: CATEGORY_LABEL[c] for c in AlertCategory},
            [CLIN.value, DV.value],
        ),
        by_priority=distribution(
            tally.priority,
            {p.value: PRIORITY_LABEL[p] for p in AlertPriority},
            [p.value for p in PRIORITY_ORDER],
        ),
        by_category_priority=[
            CountItem(
                key=f"{c.value}:{p.value}",
                label=f"{CATEGORY_LABEL[c]} · {PRIORITY_LABEL[p]}",
                count=tally.cat_priority.get((c.value, p.value), 0),
                share=share(tally.cat_priority.get((c.value, p.value), 0), total),
            )
            for c in (CLIN, DV)
            for p in PRIORITY_ORDER
        ],
        by_evidence_state=distribution(
            tally.evidence,
            {e.value: EVIDENCE_LABEL[e] for e in EvidenceState},
            [e.value for e in EvidenceState],
        ),
        by_rule=[
            RuleCount(
                rule_id=r,
                title=alert_rule_title(r),
                category=tally.rule_category[r],
                count=n,
                per_stay_day=rate(n, days),
            )
            for r, n in sorted(tally.rule.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        condition_state=distribution(tally.condition, CONDITION_LABEL, ["ACTIVE", "CLEARED"]),
        condition_duration=_durations(tally.durations),
        stays_with_alerts=len(tally.stays["any"]),
        stays_with_clinical_alerts=len(tally.stays[CLIN.value]),
        stays_with_verification_alerts=len(tally.stays[DV.value]),
        recurrences=tally.recurrences,
        stays_with_recurrence=len(tally.recurrence_stays),
        suppressed_transient=suppressed,
        trend=[
            AlertTrendBucket(
                index=i,
                label=frame.bucket_label(i),
                start_offset_seconds=int((frame.scope.bucket * i).total_seconds()),
                open_ended=open_ended and i == frame.buckets - 1,
                clinical=tally.trend[i].get(CLIN.value, 0),
                verification=tally.trend[i].get(DV.value, 0),
                exposure_stay_hours=exposure[i],
            )
            for i in range(frame.buckets)
        ],
        bucket_minutes=int(frame.scope.bucket.total_seconds() // 60),
        lifecycle=lifecycle,
        notes=notes,
    )


COMMON_NOTES = [
    "Alert rules are EXPERIMENTAL (ruleset experimental-0.1): thresholds come from ward "
    "scores or treatment targets, are not validated for ICU patients and need clinical "
    "review before any use.",
    "An alert means a rule condition was met in the recorded data. It is not a confirmed "
    "clinical event; without ground truth no alert can be called a true or false positive.",
    "Rates divide alerts by ICU stay-days inside the scope (each stay counted separately).",
]


def _replay(session: Session, frame: Frame) -> AlertAnalytics:
    studies: dict[uuid.UUID, StayStudy] = studies_for(session, frame)
    tally = _Tally(frame)
    suppressed = 0
    for stay in frame.stays:
        study = studies.get(stay.stay_id)
        if study is None:
            continue
        for ep in study.episodes:
            if ep.raised_at is None:
                if ep.cleared_at is not None and ep.cleared_at <= stay.cutoff:
                    suppressed += 1
                continue
            if not in_scope(frame, stay, ep.raised_at):
                continue
            cleared = (
                ep.cleared_at
                if ep.cleared_at is not None and ep.cleared_at <= stay.cutoff
                else None
            )
            tally.add(
                stay_id=stay.stay_id,
                bucket=frame.bucket_of(stay, ep.raised_at),
                rule_id=ep.rule_id,
                category=ep.category,
                priority=ep.priority,
                evidence=ep.evidence_state_at(stay.cutoff),
                cleared_minutes=None
                if cleared is None
                else (cleared - ep.raised_at).total_seconds() / 60,
                recurrence=ep.recurrence,
            )
    return _assemble(
        tally,
        basis="RECONSTRUCTED_REPLAY",
        basis_explanation="Alerts reconstructed by the alert engine from the data available "
        "at each instant of each stay, exactly as the replay view shows them. Historical "
        "alerts are never stored.",
        suppressed=suppressed,
        lifecycle=Lifecycle(
            available=False,
            explanation="Not available for historical replay: reconstructed alerts have no "
            "acknowledgement or resolution history, so no acknowledgement or resolution "
            "times are computed.",
        ),
        notes=[
            *COMMON_NOTES,
            "Evidence state and condition state are as of each stay's cutoff (end of the "
            "replay horizon, or discharge).",
            "Suppressed transient conditions cleared before the rule's minimum duration and "
            "were never alerts; conditions still pending at the cutoff are not counted.",
        ],
    )


def _live(session: Session, frame: Frame) -> AlertAnalytics:
    scope = frame.scope
    assert scope.start is not None and scope.end is not None
    cutoff = scope.sql_cutoff()
    where = [
        *scope.stay_filter(),
        Alert.source_dataset == scope.dataset,
        Alert.category.is_not(None),
        Alert.triggered_at > literal(scope.start),
        Alert.triggered_at <= cutoff,
    ]
    base = select().select_from(Alert).join(IcuStay, Alert.icu_stay_id == IcuStay.id)
    cleared_in_scope = Alert.condition_cleared_at.is_not(None) & (
        Alert.condition_cleared_at <= cutoff
    )
    bucket = cast(
        func.floor(
            extract("epoch", Alert.triggered_at - literal(scope.start))
            / scope.bucket.total_seconds()
        ),
        Integer,
    ).label("bucket")
    tally = _Tally(frame)
    frames = {s.stay_id: s for s in frame.stays}
    rows = session.execute(
        base.add_columns(
            Alert.icu_stay_id,
            bucket,
            Alert.rule_id,
            Alert.category,
            Alert.priority,
            Alert.evidence_state,
            cleared_in_scope,
            func.count(),
        )
        .where(*where)
        .group_by(
            Alert.icu_stay_id,
            bucket,
            Alert.rule_id,
            Alert.category,
            Alert.priority,
            Alert.evidence_state,
            cleared_in_scope,
        )
    ).tuples()
    for stay_id, b, rule_id, category, priority, evidence, cleared, n in rows:
        if stay_id not in frames:
            continue
        tally.add(
            stay_id=stay_id,
            bucket=min(max(int(b), 0), frame.buckets - 1),
            rule_id=rule_id or "unknown",
            category=category,
            priority=priority,
            evidence=evidence,
            cleared_minutes=0.0 if cleared else None,  # durations come from SQL below
            recurrence=False,
            n=int(n),
        )
    minutes = extract("epoch", Alert.condition_cleared_at - Alert.triggered_at) / 60.0
    tally.durations = [
        float(v)
        for (v,) in session.execute(
            base.add_columns(minutes)
            .where(*where, cleared_in_scope)
            .order_by(minutes)
            .limit(10_000)
        ).tuples()
    ]
    # Recurrences: CREATED events that reference an earlier alert of the same rule/scope.
    for stay_id, n in session.execute(
        base.add_columns(Alert.icu_stay_id, func.count())
        .join(AlertEvent, AlertEvent.alert_id == Alert.id)
        .where(
            *where,
            AlertEvent.event_type == AlertEventType.CREATED,
            AlertEvent.event_metadata["recurrence_of"].astext.is_not(None),
        )
        .group_by(Alert.icu_stay_id)
    ).tuples():
        tally.recurrences += int(n)
        tally.recurrence_stays.add(stay_id)

    statuses = {
        s.value: int(n)
        for s, n in session.execute(
            base.add_columns(Alert.status, func.count()).where(*where).group_by(Alert.status)
        ).tuples()
    }

    def lifecycle_times(column: Any) -> DurationStats:
        mins = extract("epoch", column - Alert.triggered_at) / 60.0
        values = [
            float(v)
            for (v,) in session.execute(
                base.add_columns(mins)
                .where(*where, column.is_not(None), column <= literal(scope.end))
                .order_by(mins)
                .limit(10_000)
            ).tuples()
        ]
        return _durations(values)

    ack = lifecycle_times(Alert.acknowledged_at)
    res = lifecycle_times(Alert.resolved_at)
    explanation = (
        "Persisted lifecycle of simulated alerts. Acknowledgements and resolutions are demo "
        "user actions in a simulation (no authentication), not clinical response times."
    )
    if ack.count == 0 and res.count == 0:
        explanation += " No alert in this window has been acknowledged or resolved."
    lifecycle = Lifecycle(
        available=True,
        explanation=explanation,
        statuses=[
            CountItem(
                key=s.value,
                label=STATUS_LABEL[s],
                count=statuses.get(s.value, 0),
                share=share(statuses.get(s.value, 0), sum(statuses.values())),
            )
            for s in AlertStatus
        ],
        acknowledged=ack.count,
        resolved=res.count,
        time_to_acknowledge=ack,
        time_to_resolve=res,
    )
    return _assemble(
        tally,
        basis="PERSISTED_LIVE",
        basis_explanation="Alerts persisted for the simulated live feed by the alert sync "
        "(the same engine as replay), with their lifecycle events. Counts reflect the alert "
        "table at request time.",
        suppressed=None,
        lifecycle=lifecycle,
        notes=[
            *COMMON_NOTES,
            "SIMULATED data: alert volume reflects the simulator's scripted scenarios, not "
            "the behaviour of real patients.",
            "Priority is the one recorded when the alert was materialized; evidence state "
            "and condition state are the latest persisted values.",
            "Suppressed transient conditions are not persisted for the live feed.",
        ],
    )


def build_alerts(session: Session, frame: Frame) -> AlertAnalytics:
    return _replay(session, frame) if frame.scope.is_replay else _live(session, frame)
