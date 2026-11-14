"""Episodes: deduplication, clearing and recurrence (pure).

An episode is one continuous period in which a rule's condition holds for one scope
(rule id + observation type + measurement method). Repeated evaluations while it holds
update the same episode (no duplicate alerts). When an evaluation no longer matches, the
episode is *cleared* at that instant; if the condition later holds again, a **new**
episode (recurrence) starts. Episodes are never deleted.

``updates`` records each change of evidence (new triggering observations or evidence
state) with its instant, so a replay at time T can show the evidence as it was at T.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.alert_engine.clinical import Match


@dataclass
class EpisodeUpdate:
    at: datetime
    match: Match


@dataclass
class Episode:
    onset: Match
    opened_at: datetime
    last_met_at: datetime
    cleared_at: datetime | None = None
    updates: list[EpisodeUpdate] = field(default_factory=list)
    # First instant at which the condition had held for the rule's minimum duration;
    # an alert exists only from here on. None while pending.
    raised_at: datetime | None = None

    @property
    def key(self) -> str:
        rule, otype, method = self.onset.key
        return f"{rule}|{otype}|{method}|{self.opened_at.isoformat()}"

    def at(self, t: datetime) -> Match:
        """Evidence as it was at ``t`` (latest update not after ``t``)."""
        current = self.onset
        for u in self.updates:
            if u.at <= t:
                current = u.match
        return current

    @property
    def latest(self) -> Match:
        return self.updates[-1].match if self.updates else self.onset


def _signature(m: Match) -> tuple[Any, ...]:
    return (m.observation_ids, m.evidence_state, m.priority, m.summary)


class EpisodeTracker:
    """``min_duration``: per rule id; episodes clearing before reaching it are suppressed
    (counted in ``suppressed``, never shown as alerts)."""

    def __init__(self, min_duration: Mapping[str, timedelta] | None = None) -> None:
        self.open: dict[tuple[str, str, str], Episode] = {}
        self._all: list[Episode] = []
        self.suppressed: Counter[str] = Counter()
        self._min = dict(min_duration or {})

    def _maybe_raise(self, ep: Episode, at: datetime) -> None:
        if ep.raised_at is None and at - ep.opened_at >= self._min.get(
            ep.onset.rule_id, timedelta(0)
        ):
            ep.raised_at = at

    def update(self, at: datetime, matches: list[Match]) -> None:
        seen = set()
        for m in matches:
            seen.add(m.key)
            ep = self.open.get(m.key)
            if ep is None:
                ep = Episode(onset=m, opened_at=at, last_met_at=at)
                self.open[m.key] = ep
                self._all.append(ep)
                self._maybe_raise(ep, at)
                continue
            ep.last_met_at = at
            self._maybe_raise(ep, at)
            if _signature(m) != _signature(ep.latest):
                ep.updates.append(EpisodeUpdate(at, m))
        for key in [k for k in self.open if k not in seen]:
            ep = self.open.pop(key)
            ep.cleared_at = at
            if ep.raised_at is None:
                self.suppressed[ep.onset.rule_id] += 1

    @property
    def all_episodes(self) -> list[Episode]:
        """Every episode in onset order, including pending and suppressed ones."""
        return list(self._all)
