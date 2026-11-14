"""Rate segments -> vasopressor courses (deterministic, pure)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Segment:
    start: datetime
    end: datetime | None  # None: open-ended in the source
    available: datetime  # = TreatmentEvent.available_at_expression()
    medication: str


@dataclass(frozen=True)
class Course:
    start: datetime
    end: datetime
    available: datetime  # when the first segment of the course became available
    medications: tuple[str, ...]
    segments: int

    @property
    def duration(self) -> timedelta:
        return self.end - self.start


def build_courses(segments: Iterable[Segment], gap: timedelta) -> list[Course]:
    """Merge segments (any vasopressor) whose start is within ``gap`` of the running end.

    Open-ended segments are treated as ending at their start (no assumed duration).
    """
    ordered = sorted(segments, key=lambda s: (s.start, s.end or s.start, s.medication))
    courses: list[Course] = []
    cur: list[Segment] = []
    cur_end: datetime | None = None
    for seg in ordered:
        end = seg.end or seg.start
        if cur and cur_end is not None and seg.start <= cur_end + gap:
            cur.append(seg)
            cur_end = max(cur_end, end)
            continue
        if cur:
            courses.append(_course(cur, cur_end))
        cur, cur_end = [seg], end
    if cur:
        courses.append(_course(cur, cur_end))
    return courses


def _course(segs: list[Segment], end: datetime | None) -> Course:
    first = segs[0]
    return Course(
        start=first.start,
        end=end or first.start,
        available=first.available,
        medications=tuple(sorted({s.medication for s in segs})),
        segments=len(segs),
    )
