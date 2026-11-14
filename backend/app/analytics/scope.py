"""Analysis scope: which source, which window, which stays and which instants.

Sources are analysed one at a time and never combined:

* ``MIMIC_IV_DEMO`` — completed historical stays analysed as **replay**. The window is a
  *replay horizon* in elapsed time since each stay's ICU admission ("first 24 h of every
  stay"); ``full`` means up to each stay's discharge. A stay contributes data, quality
  checkpoints and alerts only up to ``cutoff = admission + min(horizon, duration)``, using
  the replay availability rule, so nothing recorded later can leak into the analysis.
  (MIMIC dates are shifted for de-identification, so calendar windows are meaningless.)
* ``VIRTUAL_HOSPITAL`` — the simulated live feed, analysed over a **wall-clock window**
  ending now: ``(now - window, now]``. A stay contributes the part of its stay that
  overlaps the window (it ends at discharge, if discharged).

``SYNTHETIC_DEMO`` (invented seed data for UI development) is listed in the source
inventory but never analysed.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from sqlalchemy import func, literal
from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import InvalidRequestError
from app.models import IcuStay, Observation
from app.models.enums import SourceDataset


class AnalyticsSource(StrEnum):
    MIMIC_IV_DEMO = SourceDataset.MIMIC_IV_DEMO.value
    VIRTUAL_HOSPITAL = SourceDataset.VIRTUAL_HOSPITAL.value


class AnalyticsWindow(StrEnum):
    H1 = "1h"
    H6 = "6h"
    H24 = "24h"
    H72 = "72h"
    D7 = "7d"
    FULL = "full"


WINDOW_HOURS: dict[AnalyticsWindow, int | None] = {
    AnalyticsWindow.H1: 1,
    AnalyticsWindow.H6: 6,
    AnalyticsWindow.H24: 24,
    AnalyticsWindow.H72: 72,
    AnalyticsWindow.D7: 168,
    AnalyticsWindow.FULL: None,
}
ALLOWED_WINDOWS: dict[AnalyticsSource, tuple[AnalyticsWindow, ...]] = {
    AnalyticsSource.MIMIC_IV_DEMO: (
        AnalyticsWindow.H6,
        AnalyticsWindow.H24,
        AnalyticsWindow.H72,
        AnalyticsWindow.D7,
        AnalyticsWindow.FULL,
    ),
    AnalyticsSource.VIRTUAL_HOSPITAL: (
        AnalyticsWindow.H1,
        AnalyticsWindow.H6,
        AnalyticsWindow.H24,
        AnalyticsWindow.H72,
        AnalyticsWindow.D7,
    ),
}
DEFAULT_WINDOW = {
    AnalyticsSource.MIMIC_IV_DEMO: AnalyticsWindow.FULL,
    AnalyticsSource.VIRTUAL_HOSPITAL: AnalyticsWindow.H24,
}
# Trend bucket size per window (bounded number of buckets).
BUCKET = {
    AnalyticsWindow.H1: timedelta(minutes=5),
    AnalyticsWindow.H6: timedelta(minutes=30),
    AnalyticsWindow.H24: timedelta(hours=1),
    AnalyticsWindow.H72: timedelta(hours=3),
    AnalyticsWindow.D7: timedelta(hours=12),
    AnalyticsWindow.FULL: timedelta(days=1),
}
MAX_BUCKETS = 60
# Upper bound on stays per analysis (protects the request; far above current data).
MAX_STAYS = 2000

SOURCE_META: dict[SourceDataset, dict[str, Any]] = {
    SourceDataset.MIMIC_IV_DEMO: {
        "label": "MIMIC-IV Demo (historical replay)",
        "kind": "Historical, de-identified ICU data (PhysioNet MIMIC-IV Clinical Database "
        "Demo), analysed as replay.",
        "simulated": False,
    },
    SourceDataset.VIRTUAL_HOSPITAL: {
        "label": "Virtual Hospital (simulated live feed)",
        "kind": "SIMULATED data generated locally and published through a local FHIR server. "
        "Not real patients.",
        "simulated": True,
    },
    SourceDataset.SYNTHETIC_DEMO: {
        "label": "Synthetic seed data",
        "kind": "Invented records for UI development. Not analysed here.",
        "simulated": True,
    },
    SourceDataset.UNSPECIFIED: {
        "label": "Unspecified source",
        "kind": "Records without a recorded source. Not analysed here.",
        "simulated": False,
    },
}


@dataclass(frozen=True)
class Scope:
    source: AnalyticsSource
    window: AnalyticsWindow
    generated_at: datetime
    as_of: datetime  # the single instant every figure of one page snapshot refers to
    horizon: timedelta | None  # MIMIC replay horizon; None = full stay
    start: datetime | None  # Virtual Hospital window start (exclusive)
    end: datetime | None  # Virtual Hospital window end (inclusive) = now

    @property
    def dataset(self) -> SourceDataset:
        return SourceDataset(self.source.value)

    @property
    def is_replay(self) -> bool:
        return self.source == AnalyticsSource.MIMIC_IV_DEMO

    @property
    def mode(self) -> Literal["REPLAY_HORIZON", "LIVE_WINDOW"]:
        return "REPLAY_HORIZON" if self.is_replay else "LIVE_WINDOW"

    @property
    def bucket(self) -> timedelta:
        return BUCKET[self.window]

    # --- per-stay boundaries (Python) ---------------------------------------------------

    def stay_bounds(
        self, admission: datetime, discharge: datetime | None
    ) -> tuple[datetime, datetime] | None:
        """``(lower, cutoff)`` of the part of a stay inside the scope, or None.

        Data counts when ``available_at <= cutoff`` (and ``> start`` for the live window);
        stay time between ``lower`` and ``cutoff`` is the exposure (denominator)."""
        if self.is_replay:
            if discharge is None:
                return None  # only completed stays can be replayed
            cutoff = discharge if self.horizon is None else min(discharge, admission + self.horizon)
            return admission, cutoff
        assert self.start is not None and self.end is not None
        stop = min(discharge or self.end, self.end)
        lower = max(admission, self.start)
        return (lower, stop) if stop > lower else None

    def describe(self) -> str:
        if self.is_replay:
            if self.horizon is None:
                return "Replay of every completed stay from ICU admission to discharge."
            hours = int(self.horizon.total_seconds() // 3600)
            return (
                f"Replay of the first {hours} h of every completed stay (or to discharge "
                "if shorter); only data available by then is used."
            )
        hours = int((self.end - self.start).total_seconds() // 3600)  # type: ignore[operator]
        return f"Simulated live feed over the last {hours} h, ending now."

    # --- SQL counterparts -----------------------------------------------------------------

    def stay_filter(self) -> list[ColumnElement[bool]]:
        clauses: list[ColumnElement[bool]] = [IcuStay.source_dataset == self.dataset]
        if self.is_replay:
            clauses.append(IcuStay.discharge_time.is_not(None))
        else:
            clauses += [
                IcuStay.admission_time < literal(self.end),
                func.coalesce(IcuStay.discharge_time, literal(self.end)) > literal(self.start),
            ]
        return clauses

    def sql_lower(self) -> Any:
        if self.is_replay:
            return IcuStay.admission_time
        return func.greatest(IcuStay.admission_time, literal(self.start))

    def sql_cutoff(self) -> Any:
        if self.is_replay:
            if self.horizon is None:
                return IcuStay.discharge_time
            return func.least(IcuStay.discharge_time, IcuStay.admission_time + self.horizon)
        return func.least(
            func.coalesce(IcuStay.discharge_time, literal(self.end)), literal(self.end)
        )

    def observation_filter(self) -> list[ColumnElement[bool]]:
        """Observations of in-scope stays available inside the scope (replay rule)."""
        available = Observation.available_at_expression()
        clauses = [
            Observation.icu_stay_id == IcuStay.id,
            Observation.source_dataset == self.dataset,
            available <= self.sql_cutoff(),
        ]
        if not self.is_replay:
            clauses.append(available > literal(self.start))
        return clauses

    def bucket_origin(self) -> Any:
        """Bucket 0 starts at admission (replay) or at the window start (live)."""
        return IcuStay.admission_time if self.is_replay else literal(self.start)


# A page snapshot may pin ``as_of`` so all its requests share one boundary. Bounded so it
# cannot be used to browse arbitrary history or the future.
AS_OF_MAX_AGE = timedelta(hours=1)
AS_OF_MAX_SKEW = timedelta(minutes=2)


def resolve_as_of(as_of: datetime | None, now: datetime) -> datetime:
    if as_of is None:
        return now
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise InvalidRequestError("'as_of' must include a timezone (e.g. 2026-01-01T12:00:00Z).")
    if as_of > now + AS_OF_MAX_SKEW or as_of < now - AS_OF_MAX_AGE:
        raise InvalidRequestError(
            "'as_of' must lie within the last hour (it pins one page snapshot; it is not a "
            "history browser).",
            details={"as_of": as_of.isoformat(), "server_time": now.isoformat()},
        )
    return min(as_of, now)


def resolve_scope(
    source: AnalyticsSource,
    window: AnalyticsWindow | None,
    now: datetime,
    as_of: datetime | None = None,
) -> Scope:
    instant = resolve_as_of(as_of, now)
    chosen = window or DEFAULT_WINDOW[source]
    if chosen not in ALLOWED_WINDOWS[source]:
        allowed = ", ".join(w.value for w in ALLOWED_WINDOWS[source])
        raise InvalidRequestError(
            f"Window '{chosen.value}' is not supported for {source.value}; use one of: {allowed}.",
            details={"window": chosen.value, "allowed": [w.value for w in ALLOWED_WINDOWS[source]]},
        )
    hours = WINDOW_HOURS[chosen]
    if source == AnalyticsSource.MIMIC_IV_DEMO:
        return Scope(
            source=source,
            window=chosen,
            generated_at=now,
            as_of=instant,
            horizon=None if hours is None else timedelta(hours=hours),
            start=None,
            end=None,
        )
    assert hours is not None
    return Scope(
        source=source,
        window=chosen,
        generated_at=now,
        as_of=instant,
        horizon=None,
        start=instant - timedelta(hours=hours),
        end=instant,
    )


def bucket_count(scope: Scope, longest: timedelta) -> int:
    """Buckets needed to cover ``longest`` (replay: longest in-scope stay)."""
    if not scope.is_replay:
        assert scope.start is not None and scope.end is not None
        longest = scope.end - scope.start
    n = max(1, math.ceil(longest / scope.bucket))
    return min(n, MAX_BUCKETS)
