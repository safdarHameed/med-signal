"""Per-stay compact records computed by the *existing* engines (no new definitions).

For each stay of a source, one pass runs the alert-engine timeline
(``alert_engine.timeline.build_timeline``), which already runs the data-quality engine at
every evaluation instant using only data available at that instant. This module keeps
compact aggregates and discards the observations:

* ``EpisodeRec``  — each alert-engine episode (rule, category, priority when raised,
  evidence-state history, onset / raised / cleared instants, recurrence flag).
* ``Checkpoint``  — the data-quality assessment at every whole hour since admission
  (exactly what the replay view shows at that time), reduced to statuses and finding ids.
* ``ScreenFlag``  — plausibility screening of each observation once
  (``data_quality.plausibility.check_value``, as in ``data_quality.evaluate``).

Observations are streamed from one query ordered by stay (``yield_per``), so at most one
stay's observations are in memory at a time. Results for historical replay sources are
cached per source and data version; the live source is computed per request (its
timeline ends "now").
"""

import bisect
import itertools
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alert_engine.config import RULESET_VERSION
from app.alert_engine.timeline import build_timeline
from app.analytics.scope import MAX_STAYS
from app.core.errors import InvalidRequestError
from app.data_quality.config import DEFAULT_PROFILE
from app.data_quality.plausibility import check_value
from app.data_quality.schemas import DataQualityAssessment
from app.data_quality.types import ObsView, QualityLevel, Severity
from app.models import IcuStay, Observation
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    EvidenceState,
    ObservationType,
    SourceDataset,
)

CHECKPOINT = timedelta(hours=1)
STREAM_BATCH = 2000


@dataclass(frozen=True)
class EpisodeRec:
    rule_id: str
    category: AlertCategory
    scope_type: ObservationType | None
    priority: AlertPriority  # when raised
    opened_at: datetime
    raised_at: datetime | None  # None: never reached the minimum duration
    cleared_at: datetime | None
    states: tuple[tuple[datetime, EvidenceState], ...]  # onset + changes, oldest first
    recurrence: bool  # an earlier raised episode of the same rule and scope exists

    def evidence_state_at(self, t: datetime) -> EvidenceState:
        state = self.states[0][1]
        for at, s in self.states:
            if at <= t:
                state = s
        return state


@dataclass(frozen=True)
class Flag:
    dimension: str
    rule_id: str
    severity: Severity
    observation_type: ObservationType | None


@dataclass(frozen=True)
class Checkpoint:
    at: datetime
    overall: QualityLevel
    dimensions: tuple[tuple[str, QualityLevel], ...]
    flags: tuple[Flag, ...]
    # Age (charted time -> checkpoint) of the freshest value per type, seconds.
    freshest_age: tuple[tuple[ObservationType, int], ...]


@dataclass(frozen=True)
class ScreenFlag:
    available_at: datetime
    observation_type: ObservationType
    rule_id: str
    severity: Severity


@dataclass(frozen=True)
class StayStudy:
    stay_id: uuid.UUID
    admission: datetime
    discharge: datetime | None
    end: datetime  # timeline end (discharge, or now for live stays)
    available: tuple[datetime, ...]  # sorted availability instants of its observations
    episodes: tuple[EpisodeRec, ...]
    checkpoints: tuple[Checkpoint, ...]
    screen_flags: tuple[ScreenFlag, ...]

    def available_count(self, lower: datetime | None, cutoff: datetime) -> int:
        hi = bisect.bisect_right(self.available, cutoff)
        lo = 0 if lower is None else bisect.bisect_right(self.available, lower)
        return max(0, hi - lo)


def _checkpoint(at: datetime, a: DataQualityAssessment) -> Checkpoint:
    flags = tuple(
        Flag(d.dimension, f.rule_id, f.severity, f.observation_type)
        for d in a.dimensions
        for f in d.findings
    )
    freshest: dict[ObservationType, int] = {}
    for m in a.measurements:
        freshest[m.observation_type] = min(
            freshest.get(m.observation_type, m.age_seconds), m.age_seconds
        )
    return Checkpoint(
        at=at,
        overall=a.overall_status,
        dimensions=tuple((d.dimension, d.status) for d in a.dimensions),
        flags=flags,
        freshest_age=tuple(sorted(freshest.items())),
    )


def study_stay(
    stay_id: uuid.UUID,
    admission: datetime,
    discharge: datetime | None,
    end: datetime,
    observations: list[ObsView],
) -> StayStudy:
    checkpoints: list[Checkpoint] = []

    def observe(at: datetime, assessment: DataQualityAssessment) -> None:
        offset = at - admission
        if offset >= CHECKPOINT and offset % CHECKPOINT == timedelta(0):
            checkpoints.append(_checkpoint(at, assessment))

    timeline = build_timeline(observations, admission, end, on_assessment=observe)
    episodes: list[EpisodeRec] = []
    raised_scopes: set[tuple[str, str, str]] = set()
    ordered = sorted(
        timeline.episodes, key=lambda e: (e.raised_at or e.opened_at, e.opened_at, e.key)
    )
    for ep in ordered:
        recurrence = ep.raised_at is not None and ep.onset.key in raised_scopes
        if ep.raised_at is not None:
            raised_scopes.add(ep.onset.key)
        episodes.append(
            EpisodeRec(
                rule_id=ep.onset.rule_id,
                category=ep.onset.category,
                scope_type=ep.onset.scope_type,
                priority=ep.at(ep.raised_at or ep.opened_at).priority,
                opened_at=ep.opened_at,
                raised_at=ep.raised_at,
                cleared_at=ep.cleared_at,
                states=(
                    (ep.opened_at, ep.onset.evidence_state),
                    *((u.at, u.match.evidence_state) for u in ep.updates),
                ),
                recurrence=recurrence,
            )
        )
    profile = DEFAULT_PROFILE
    flags = []
    for o in observations:
        rule = profile.plausibility.get(o.observation_type)
        f = check_value(o, rule) if rule is not None else None
        if f is not None:
            flags.append(ScreenFlag(o.available_at, o.observation_type, f.rule_id, f.severity))
    return StayStudy(
        stay_id=stay_id,
        admission=admission,
        discharge=discharge,
        end=end,
        available=tuple(sorted(o.available_at for o in observations)),
        episodes=tuple(episodes),
        checkpoints=tuple(sorted(checkpoints, key=lambda c: c.at)),
        screen_flags=tuple(flags),
    )


# --- loading ------------------------------------------------------------------------------


_COLUMNS = (
    Observation.icu_stay_id,
    Observation.id,
    Observation.observation_type,
    Observation.measurement_method,
    Observation.numeric_value,
    Observation.unit,
    Observation.normalized_value,
    Observation.normalized_unit,
    Observation.charted_at,
    Observation.recorded_at,
    Observation.recorded_at_is_fallback,
    Observation.received_at,
    Observation.source_dataset,
    Observation.source_table,
    Observation.source_item_identifier,
)


def _view(row: Any) -> ObsView:
    return ObsView(
        id=row.id,
        observation_type=row.observation_type,
        measurement_method=row.measurement_method,
        value=row.numeric_value,
        unit=row.unit,
        normalized_value=row.normalized_value,
        normalized_unit=row.normalized_unit,
        charted_at=row.charted_at,
        recorded_at=row.recorded_at,
        recorded_at_is_fallback=row.recorded_at_is_fallback,
        received_at=row.received_at,
        source_dataset=row.source_dataset,
        source_table=row.source_table,
        source_item_identifier=row.source_item_identifier,
    )


def _stream_observations(
    session: Session, dataset: SourceDataset, stay_ids: list[uuid.UUID]
) -> Iterator[tuple[uuid.UUID, list[ObsView]]]:
    """(stay id, its observations) one stay at a time, from a single streamed query of
    plain column rows (no ORM identity map), so memory is bounded by the largest stay."""
    if not stay_ids:
        return
    rows = session.execute(
        select(*_COLUMNS)
        .where(Observation.icu_stay_id.in_(stay_ids), Observation.source_dataset == dataset)
        .order_by(Observation.icu_stay_id)
        .execution_options(yield_per=STREAM_BATCH)
    )
    for stay_id, group in itertools.groupby(rows, key=lambda r: r.icu_stay_id):
        yield stay_id, [_view(r) for r in group]


StayRow = tuple[uuid.UUID, datetime, datetime | None]


def study_stays(
    session: Session,
    dataset: SourceDataset,
    stays: list[StayRow],
    *,
    end_for_active: datetime | None = None,
) -> list[StayStudy]:
    """Study each ``(stay id, admission, discharge)``. Active stays end at ``end_for_active``."""
    if len(stays) > MAX_STAYS:
        raise InvalidRequestError(
            f"Too many stays to analyse in one request ({len(stays)} > {MAX_STAYS}); "
            "choose a shorter window."
        )
    meta = {sid: (adm, dis) for sid, adm, dis in stays}
    out: dict[uuid.UUID, StayStudy] = {}
    seen: set[uuid.UUID] = set()
    for stay_id, observations in _stream_observations(session, dataset, list(meta)):
        adm, dis = meta[stay_id]
        end = dis if dis is not None else end_for_active
        assert end is not None
        if end < adm:
            continue
        out[stay_id] = study_stay(stay_id, adm, dis, end, observations)
        seen.add(stay_id)
    for sid, (adm, dis) in meta.items():  # stays without observations still count
        if sid not in seen:
            end = dis if dis is not None else end_for_active
            if end is not None and end >= adm:
                out[sid] = study_stay(sid, adm, dis, end, [])
    return [out[sid] for sid, _, _ in stays if sid in out]


# --- cache (historical replay sources only) --------------------------------------------------

_CACHE: dict[SourceDataset, tuple[tuple[Any, ...], list[StayStudy], datetime]] = {}
_LOCK = threading.Lock()


def data_version(session: Session, dataset: SourceDataset) -> tuple[Any, ...]:
    obs = session.execute(
        select(func.count(), func.max(Observation.created_at), func.max(Observation.received_at))
        .select_from(Observation)
        .where(Observation.source_dataset == dataset)
    ).one()
    stays = session.execute(
        select(func.count(), func.max(IcuStay.updated_at), func.max(IcuStay.discharge_time))
        .select_from(IcuStay)
        .where(IcuStay.source_dataset == dataset)
    ).one()
    return (*obs, *stays, RULESET_VERSION, DEFAULT_PROFILE.name)


def completed_stays(session: Session, dataset: SourceDataset) -> list[StayRow]:
    rows = session.execute(
        select(IcuStay.id, IcuStay.admission_time, IcuStay.discharge_time)
        .where(IcuStay.source_dataset == dataset, IcuStay.discharge_time.is_not(None))
        .order_by(IcuStay.admission_time, IcuStay.id)
        .limit(MAX_STAYS + 1)
    ).tuples()
    return list(rows)


def replay_studies(session: Session, dataset: SourceDataset) -> list[StayStudy]:
    """Studies of every completed stay of a historical source (cached by data version)."""
    with _LOCK:
        version = data_version(session, dataset)
        cached = _CACHE.get(dataset)
        if cached is not None and cached[0] == version:
            return cached[1]
        studies = study_stays(session, dataset, completed_stays(session, dataset))
        _CACHE[dataset] = (version, studies, datetime.now(UTC))
        return studies


def replay_computed_at(dataset: SourceDataset) -> datetime | None:
    """When the cached replay analysis was computed (it is only served while the source's
    data version is unchanged, so it is never stale relative to the data)."""
    cached = _CACHE.get(dataset)
    return None if cached is None else cached[2]


def is_cached(session: Session, dataset: SourceDataset) -> bool:
    cached = _CACHE.get(dataset)
    return cached is not None and cached[0] == data_version(session, dataset)


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
