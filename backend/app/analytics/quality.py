"""B. Data quality: the existing engine's results, aggregated without reinterpretation.

* **Checkpoints**: the data-quality assessment of each stay at every whole hour since
  admission (``analytics.study``), i.e. exactly what the replay / live view shows at that
  time, using only data available then. Distributions count stay-hour checkpoints.
* **Findings**: per rule, the number of checkpoints at which it fired. INFO findings are
  context and never change a status; they are listed but not counted as flagged.
* **Measurement age** (charted time -> checkpoint), **availability delay**, **recording
  delay** and **receipt delay** are reported separately.
* **Screening**: each in-scope observation checked once by the plausibility rules.

The experimental reliability index is deliberately not aggregated.
"""

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.analytics.common import (
    DIMENSIONS,
    TYPE_LABEL,
    Frame,
    dq_label,
    in_scope,
    percentiles,
    share,
    studies_for,
)
from app.analytics.schemas import (
    AgeStats,
    CountItem,
    DelayStats,
    DimensionBreakdown,
    FindingCount,
    FlaggedCategory,
    QualityAnalytics,
    ScreeningSummary,
    StatusCount,
    TimingSummary,
    Unavailable,
)
from app.analytics.study import CHECKPOINT, Checkpoint, StayStudy
from app.data_quality.engine import DIMENSION_ORDER
from app.data_quality.types import SEVERITY_RANK, QualityLevel, Severity
from app.models import IcuStay, Observation
from app.models.enums import ObservationType

STATUS_ORDER = (
    QualityLevel.GOOD,
    QualityLevel.WARNING,
    QualityLevel.FAIL,
    QualityLevel.INSUFFICIENT_DATA,
)
TOP_FLAGGED = 10
_SEV_RANK = {Severity.INFO: 0, Severity.WARNING: 1, Severity.FAIL: 2}


def _statuses(counts: Counter[QualityLevel], total: int) -> list[StatusCount]:
    keys = list(STATUS_ORDER) + [k for k in counts if k not in STATUS_ORDER]
    return [
        StatusCount(status=k, count=counts.get(k, 0), share=share(counts.get(k, 0), total))
        for k in keys
    ]


def _checkpoints(frame: Frame, studies: dict[Any, StayStudy]) -> list[Checkpoint]:
    out = []
    for stay in frame.stays:
        study = studies.get(stay.stay_id)
        if study is not None:
            out += [c for c in study.checkpoints if in_scope(frame, stay, c.at)]
    return out


def _delay(
    session: Session, frame: Frame, later: Any, extra: list[ColumnElement[bool]]
) -> DelayStats:
    minutes = extract("epoch", later - Observation.charted_at) / 60.0
    row = session.execute(
        select(
            func.count(),
            func.percentile_cont(0.5).within_group(minutes),
            func.percentile_cont(0.9).within_group(minutes),
            func.max(minutes),
        )
        .select_from(Observation)
        .join(IcuStay, Observation.icu_stay_id == IcuStay.id)
        .where(*frame.scope.stay_filter(), *frame.scope.observation_filter(), *extra)
    ).one()
    n = int(row[0])

    def r(v: Any) -> float | None:
        return None if v is None or n == 0 else round(float(v), 1)

    return DelayStats(
        observations=n, median_minutes=r(row[1]), p90_minutes=r(row[2]), max_minutes=r(row[3])
    )


def _timing(session: Session, frame: Frame) -> TimingSummary:
    counts = session.execute(
        select(
            func.count().filter(Observation.recorded_at_is_fallback.is_(True)),
            func.count().filter(Observation.recorded_at < Observation.charted_at),
        )
        .select_from(Observation)
        .join(IcuStay, Observation.icu_stay_id == IcuStay.id)
        .where(*frame.scope.stay_filter(), *frame.scope.observation_filter())
    ).one()
    return TimingSummary(
        availability_delay=_delay(session, frame, Observation.available_at_expression(), []),
        recording_delay=_delay(
            session,
            frame,
            Observation.recorded_at,
            [Observation.recorded_at.is_not(None), Observation.recorded_at_is_fallback.is_(False)],
        ),
        receipt_delay=None
        if frame.scope.is_replay
        else _delay(
            session, frame, Observation.received_at, [Observation.received_at.is_not(None)]
        ),
        availability_inferred=int(counts[0]),
        recorded_before_charted=int(counts[1]),
    )


def build_quality(session: Session, frame: Frame) -> QualityAnalytics:
    studies = studies_for(session, frame)
    checkpoints = _checkpoints(frame, studies)
    total = len(checkpoints)

    overall: Counter[QualityLevel] = Counter(c.overall for c in checkpoints)
    dim_status: dict[str, Counter[QualityLevel]] = defaultdict(Counter)
    dim_flagged: Counter[str] = Counter()
    rule_hits: Counter[tuple[str, str]] = Counter()
    rule_sev: dict[tuple[str, str], Severity] = {}
    type_hits: Counter[tuple[ObservationType, str, str]] = Counter()
    ages: dict[ObservationType, list[float]] = defaultdict(list)
    for c in checkpoints:
        for dim, status in c.dimensions:
            dim_status[dim][status] += 1
        flagged_dims = set()
        seen_rules = set()
        seen_types = set()
        for f in c.flags:
            key = (f.dimension, f.rule_id)
            if key not in rule_sev or _SEV_RANK[f.severity] > _SEV_RANK[rule_sev[key]]:
                rule_sev[key] = f.severity
            seen_rules.add(key)
            if f.severity != Severity.INFO:
                flagged_dims.add(f.dimension)
                if f.observation_type is not None:
                    seen_types.add((f.observation_type, f.dimension, f.rule_id))
        rule_hits.update(seen_rules)
        dim_flagged.update(flagged_dims)
        type_hits.update(seen_types)
        for otype, age in c.freshest_age:
            ages[otype].append(age / 60)

    dimensions = []
    for dim in DIMENSION_ORDER:
        label, description = DIMENSIONS[dim]
        findings = sorted(
            (
                FindingCount(
                    rule_id=rule,
                    label=dq_label(rule),
                    dimension=d,
                    severity=rule_sev[(d, rule)],
                    checkpoints=n,
                    share_of_checkpoints=share(n, total),
                )
                for (d, rule), n in rule_hits.items()
                if d == dim
            ),
            key=lambda f: (f.severity == Severity.INFO, -f.checkpoints, f.rule_id),
        )
        dimensions.append(
            DimensionBreakdown(
                dimension=dim,
                label=label,
                description=description,
                statuses=_statuses(dim_status[dim], total),
                checkpoints_flagged=dim_flagged.get(dim, 0),
                findings=findings,
            )
        )

    top = [
        FlaggedCategory(
            observation_type=otype,
            rule_id=rule,
            label=dq_label(rule),
            dimension=dim,
            severity=rule_sev[(dim, rule)],
            checkpoints=n,
        )
        for (otype, dim, rule), n in sorted(
            type_hits.items(), key=lambda kv: (-kv[1], kv[0][0].value, kv[0][2])
        )[:TOP_FLAGGED]
    ]

    measurement_age = []
    for otype in ObservationType:
        med, p90 = percentiles(ages.get(otype, []))
        measurement_age.append(
            AgeStats(
                observation_type=otype,
                checkpoints_with_value=len(ages.get(otype, [])),
                median_minutes=med,
                p90_minutes=p90,
            )
        )

    screened = 0
    flagged_rule: Counter[str] = Counter()
    flagged_type: Counter[str] = Counter()
    for stay in frame.stays:
        study = studies.get(stay.stay_id)
        if study is None:
            continue
        lower = None if frame.scope.is_replay else frame.scope.start
        screened += study.available_count(lower, stay.cutoff)
        for sf in study.screen_flags:
            if in_scope(frame, stay, sf.available_at):
                flagged_rule[sf.rule_id] += 1
                flagged_type[sf.observation_type.value] += 1
    flagged = sum(flagged_rule.values())

    notes = [
        "Each checkpoint is one stay at one whole hour since admission, assessed with only "
        "the data available at that time (as the replay view shows it).",
        "Overall status is the most severe status among assessed dimensions; "
        "INSUFFICIENT_DATA means no dimension could be assessed yet.",
        "A missing measurement (completeness) is not described as a faulty measurement: "
        "charting schedules and clinical context usually explain it.",
        "Measurement age is measured from the charted time; availability and recording "
        "delays are reported separately.",
    ]
    if not frame.scope.is_replay:
        notes.append(
            "SIMULATED data. If the simulation is stopped while stays remain open, values "
            "keep ageing, so freshness and completeness checks fail as expected."
        )
    return QualityAnalytics(
        scope=frame.info(),
        checkpoint_interval_minutes=int(CHECKPOINT.total_seconds() // 60),
        checkpoints=total,
        overall=_statuses(overall, total),
        dimensions=dimensions,
        top_flagged=top,
        measurement_age=measurement_age,
        timing=_timing(session, frame),
        screening=ScreeningSummary(
            screened=screened,
            flagged=flagged,
            by_rule=[
                CountItem(key=k, label=dq_label(k), count=n, share=share(n, screened))
                for k, n in flagged_rule.most_common()
            ],
            by_type=[
                CountItem(
                    key=k, label=TYPE_LABEL[ObservationType(k)], count=n, share=share(n, screened)
                )
                for k, n in flagged_type.most_common()
            ],
        ),
        not_reported=[
            Unavailable(
                metric="Aggregate reliability index",
                reason="The engine's reliability index is an experimental per-assessment "
                "summary, not a probability or validated confidence; averaging it would "
                "suggest a precision it does not have. Statuses and findings are reported "
                "instead.",
            ),
            Unavailable(
                metric="Device-fault or measurement-error rate",
                reason="Findings mark values for verification. No reference data says which "
                "values were actually wrong, so no error rate can be computed.",
            ),
        ],
        notes=notes,
    )


assert set(SEVERITY_RANK) <= set(STATUS_ORDER)
