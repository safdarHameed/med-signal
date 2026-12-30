"""Deterministic alert timeline for one stay (replay-safe by construction).

Evaluation instants: every distinct availability instant of the stay's observations
(never before admission) plus a regular grid (``EVALUATION_GRID``) for time-driven
conditions such as overdue measurements, up to ``end``. At each instant only
observations available at that instant are used (``ObsView.available_at``, the replay
rule including MedSignal receipt time), the data-quality engine is run on that same
set, and clinical and verification rules are evaluated. Episodes are tracked across
instants.

Because the state at an instant depends only on data available at that instant, the
timeline computed to a later end contains exactly the same episodes up to T as one
computed to T (clipping is exact; proven by tests). Results are cached per stay and
data version.
"""

import bisect
import threading
import uuid
from collections import OrderedDict, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.alert_engine.clinical import evaluate_clinical
from app.alert_engine.config import (
    CLINICAL_RULES,
    EVALUATION_GRID,
    MIN_DURATION,
    VERIFICATION_RULES,
)
from app.alert_engine.episodes import Episode, EpisodeTracker
from app.alert_engine.verification import evaluate_verification
from app.data_quality.config import DEFAULT_PROFILE, MonitoringProfile
from app.data_quality.engine import assess
from app.data_quality.loader import longest_window_min
from app.data_quality.schemas import DataQualityAssessment
from app.data_quality.types import ObsView

# Optional observer of each instant's data-quality assessment (used by analytics, which
# reuses these assessments instead of running the engine a second time).
AssessmentObserver = Callable[[datetime, DataQualityAssessment], None]


def evaluation_instants(
    observations: Sequence[ObsView], admission: datetime, end: datetime
) -> list[datetime]:
    instants = {max(o.available_at, admission) for o in observations if o.available_at <= end}
    t = admission
    while t <= end:
        instants.add(t)
        t += EVALUATION_GRID
    return sorted(instants)


class _History:
    """Available observations per (type, method), sorted oldest -> newest (sort_key order)."""

    def __init__(self) -> None:
        self.series: dict[tuple[object, object], list[ObsView]] = defaultdict(list)

    def add(self, o: ObsView) -> None:
        lst = self.series[(o.observation_type, o.measurement_method)]
        bisect.insort(lst, o, key=_order)

    def bounded(
        self, at: datetime, recent: timedelta, trend: timedelta, keep: int
    ) -> list[ObsView]:
        """The latest ``keep`` values and the trend window per series, plus every value
        charted within ``recent`` of ``at``: exactly what the rules and the data-quality
        engine consume (the same bound the replay data-quality loader uses)."""
        out: list[ObsView] = []
        for lst in self.series.values():
            latest = lst[-1]
            start = min(
                bisect.bisect_left(lst, at - recent, key=lambda o: o.charted_at),
                bisect.bisect_left(lst, latest.charted_at - trend, key=lambda o: o.charted_at),
                max(len(lst) - keep, 0),
            )
            out.extend(lst[start:])
        return out


def _order(o: ObsView) -> tuple[object, ...]:
    recorded = o.recorded_at or o.charted_at
    return (o.charted_at, recorded, str(o.id))


@dataclass
class Timeline:
    episodes: list[Episode]  # all, including pending/suppressed (see Episode.raised_at)
    instants: int


def build_timeline(
    observations: Sequence[ObsView],
    admission: datetime,
    end: datetime,
    *,
    profile: MonitoringProfile = DEFAULT_PROFILE,
    on_assessment: AssessmentObserver | None = None,
) -> Timeline:
    ordered = sorted(observations, key=lambda o: (o.available_at, str(o.id)))
    tracker = EpisodeTracker(MIN_DURATION)
    history = _History()
    recent = timedelta(minutes=longest_window_min(profile))
    trend = max((r.trend_window for r in CLINICAL_RULES if r.trend_window), default=timedelta(0))
    keep = max(r.consecutive for r in CLINICAL_RULES) + 1
    i = 0
    instants = evaluation_instants(ordered, admission, end)
    for at in instants:
        while i < len(ordered) and ordered[i].available_at <= at:
            history.add(ordered[i])
            i += 1
        available = history.bounded(at, recent, trend, keep)
        quality = assess(available, at, admission, profile=profile)
        if on_assessment is not None:
            on_assessment(at, quality)
        matches = evaluate_clinical(CLINICAL_RULES, available, quality, at)
        matches += evaluate_verification(VERIFICATION_RULES, quality, at)
        tracker.update(at, matches)
    return Timeline(episodes=tracker.all_episodes, instants=len(instants))


_CACHE: "OrderedDict[tuple[object, ...], Timeline]" = OrderedDict()
_CACHE_SIZE = 64
_CACHE_LOCK = threading.Lock()  # sync endpoints run in a threadpool


def cached_timeline(
    stay_id: uuid.UUID,
    data_version: tuple[object, ...],
    available_count: int,
    load: Callable[[], Sequence[ObsView]],
    admission: datetime,
    end: datetime,
) -> Timeline:
    """Timeline of a stay up to ``end``, built at most once per distinct result.

    ``end`` only enters ``build_timeline`` through the evaluation instants: the
    availability instants of the observations available by ``end`` and the grid points
    up to ``end``. For one data version the set of available observations only grows
    with ``end``, so two ends with the same ``available_count`` and the same number of
    grid steps yield the same timeline. Keying on those (not on ``end`` itself) lets a
    live view, whose end is "now", reuse the timeline until new data arrives or the next
    grid point passes. ``load`` is only called on a miss.
    """
    key = (stay_id, data_version, available_count, (end - admission) // EVALUATION_GRID)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            _CACHE.move_to_end(key)
            return cached
    timeline = build_timeline(load(), admission, end)
    with _CACHE_LOCK:
        _CACHE[key] = timeline
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
    return timeline


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()
