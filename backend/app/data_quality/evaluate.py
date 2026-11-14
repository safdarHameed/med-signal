"""Aggregate evaluation of the data-quality rules on the locally ingested MIMIC-IV demo.

    python -m app.data_quality.evaluate [--step-minutes 60] [--out DIR]

Read-only. Writes aggregate counts only (no patient, stay or row identifiers, no
individual timestamps) to data/processed/data_quality/ (git-ignored).

Two analyses:
  1. Value screening: every ingested observation is checked once against the
     plausibility rules (counts by rule, type and method; value summaries).
  2. Replay checkpoints: the engine is run at every ``step`` of every stay exactly as the
     replay API would (only data available at that instant), giving status
     distributions, freshness ages and completeness patterns.

These are descriptive statistics about recorded data. They do not show that the rules
detect device faults, nor anything about clinical accuracy.
"""

import argparse
import bisect
import json
import logging
import statistics
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_inspection.dataset import REPO_ROOT
from app.data_quality.config import DEFAULT_PROFILE
from app.data_quality.engine import assess
from app.data_quality.loader import longest_window_min
from app.data_quality.plausibility import check_value
from app.data_quality.types import ObsView, sort_key
from app.db.session import get_sessionmaker
from app.models import IcuStay, Observation
from app.models.enums import SourceDataset

logger = logging.getLogger("medsignal.data_quality")
DEFAULT_OUT = REPO_ROOT / "data" / "processed" / "data_quality"
# (admission, discharge, observations) for one completed stay.
StayData = tuple[datetime, datetime, list[ObsView]]


def _pct(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    qs = statistics.quantiles(values, n=20, method="inclusive") if len(values) > 1 else values * 19
    return {
        "n": len(values),
        "p05": round(qs[0], 1),
        "median": round(statistics.median(values), 1),
        "p95": round(qs[18], 1),
        "max": round(max(values), 1),
    }


def value_screening(views: list[ObsView]) -> dict[str, Any]:
    profile = DEFAULT_PROFILE
    by_rule: Counter[str] = Counter()
    by_type_method: Counter[str] = Counter()
    values: dict[str, list[float]] = defaultdict(list)
    for o in views:
        f = check_value(o, profile.plausibility[o.observation_type])
        if f is None:
            continue
        by_rule[f"{f.rule_id} ({f.severity.value})"] += 1
        key = f"{o.observation_type.value} / {o.measurement_method.value} / {f.rule_id}"
        by_type_method[key] += 1
        if f.value is not None:
            values[key].append(f.value)
    return {
        "observations_screened": len(views),
        "flagged_observations": sum(by_type_method.values()),
        "by_rule": dict(by_rule.most_common()),
        "by_type_method_rule": {
            k: {"count": n, "values": _pct(values[k])} for k, n in sorted(by_type_method.items())
        },
    }


def checkpoint_analysis(stays: list[StayData], step_min: int) -> dict[str, Any]:
    overall: Counter[str] = Counter()
    dimension_status: dict[str, Counter[str]] = defaultdict(Counter)
    rule_checkpoints: Counter[str] = Counter()
    missing_by_type: Counter[str] = Counter()
    stale_by_type: Counter[str] = Counter()
    ages_by_type: dict[str, list[float]] = defaultdict(list)
    index_values: list[float] = []
    completeness_assessed = 0
    window = timedelta(minutes=longest_window_min(DEFAULT_PROFILE))
    checkpoints = 0

    for admission, discharge, views in stays:
        ordered = sorted(views, key=lambda o: o.available_at)
        avail_keys = [o.available_at for o in ordered]
        latest: dict[Any, ObsView] = {}
        pointer = 0
        t = admission + timedelta(minutes=step_min)
        while t <= discharge:
            end = bisect.bisect_right(avail_keys, t)
            for o in ordered[pointer:end]:  # incremental latest per (type, method)
                key = (o.observation_type, o.measurement_method)
                if key not in latest or sort_key(o) < sort_key(latest[key]):
                    latest[key] = o
            pointer = end
            recent = [o for o in ordered[:end] if o.charted_at > t - window]
            subset = {o.id: o for o in [*latest.values(), *recent]}.values()
            a = assess(list(subset), t, admission)
            checkpoints += 1
            overall[a.overall_status.value] += 1
            if a.reliability_index is not None:
                index_values.append(a.reliability_index)
            for d in a.dimensions:
                dimension_status[d.dimension][d.status.value] += 1
                for rule in {f.rule_id for f in d.findings}:
                    rule_checkpoints[rule] += 1
                if d.dimension == "completeness" and d.assessed_items:
                    completeness_assessed += 1
                    for f in d.findings:
                        if f.observation_type:
                            missing_by_type[f.observation_type.value] += 1
                if d.dimension == "freshness":
                    for f in d.findings:
                        if (
                            f.observation_type
                            and f.rule_id.startswith("FRESH-")
                            and f.rule_id != "FRESH-NO-VALUE"
                        ):
                            stale_by_type[f.observation_type.value] += 1
            best: dict[str, int] = {}
            for m in a.measurements:
                t_name = m.observation_type.value
                best[t_name] = min(best.get(t_name, m.age_seconds), m.age_seconds)
            for t_name, age in best.items():
                ages_by_type[t_name].append(age / 60)
            t += timedelta(minutes=step_min)

    return {
        "step_minutes": step_min,
        "checkpoints": checkpoints,
        "overall_status": dict(overall.most_common()),
        "dimension_status": {k: dict(v.most_common()) for k, v in sorted(dimension_status.items())},
        "checkpoints_with_rule": dict(rule_checkpoints.most_common()),
        "freshness_age_minutes_of_freshest_value_by_type": {
            k: _pct(v) for k, v in sorted(ages_by_type.items())
        },
        "stale_checkpoint_fraction_by_type": {
            k: round(stale_by_type[k] / checkpoints, 4) for k in sorted(ages_by_type)
        }
        if checkpoints
        else {},
        "completeness_missing_fraction_by_type": {
            k: round(n / completeness_assessed, 4) for k, n in sorted(missing_by_type.items())
        }
        if completeness_assessed
        else {},
        "reliability_index": _pct(index_values),
    }


def load_stays(session: Session) -> list[StayData]:
    stays = session.scalars(
        select(IcuStay)
        .where(
            IcuStay.source_dataset == SourceDataset.MIMIC_IV_DEMO,
            IcuStay.discharge_time.is_not(None),
        )
        .order_by(IcuStay.admission_identifier)
    ).all()
    out = []
    for stay in stays:
        rows = session.scalars(select(Observation).where(Observation.icu_stay_id == stay.id)).all()
        assert stay.discharge_time is not None
        out.append(
            (stay.admission_time, stay.discharge_time, [ObsView.from_model(o) for o in rows])
        )
    return out


def render_markdown(report: dict[str, Any]) -> str:
    vs, cp = report["value_screening"], report["checkpoints"]
    lines = [
        "# Data-quality evaluation — MIMIC-IV Demo (aggregate)",
        "",
        f"Profile `{report['profile']}` · {report['stays']} stays · generated "
        f"{report['generated_at']}. Aggregate counts only. Descriptive, not a measure of "
        "device-fault detection or clinical accuracy.",
        "",
        "## Value screening (each observation once)",
        "",
        f"{vs['flagged_observations']:,} of {vs['observations_screened']:,} observations flagged.",
        "",
        "| type / method / rule | count | median value | min..max |",
        "|---|---:|---:|---|",
    ]
    for k, v in vs["by_type_method_rule"].items():
        s = v["values"] or {}
        lines.append(
            f"| {k} | {v['count']} | {s.get('median', '—')} | "
            f"{s.get('p05', '—')}..{s.get('max', '—')} |"
        )
    lines += [
        "",
        f"## Replay checkpoints (every {cp['step_minutes']} min)",
        "",
        f"{cp['checkpoints']:,} checkpoints. Overall status: {cp['overall_status']}",
        "",
        "| dimension | status counts |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in cp["dimension_status"].items()]
    lines += ["", "| rule | checkpoints where it fired |", "|---|---:|"]
    lines += [f"| {k} | {v:,} |" for k, v in cp["checkpoints_with_rule"].items()]
    lines += [
        "",
        "| type | freshest-value age (min) median / p95 | stale fraction | missing fraction |",
        "|---|---|---:|---:|",
    ]
    for k, v in cp["freshness_age_minutes_of_freshest_value_by_type"].items():
        lines.append(
            f"| {k} | {v['median']} / {v['p95']} | "
            f"{cp['stale_checkpoint_fraction_by_type'].get(k, 0):.1%} | "
            f"{cp['completeness_missing_fraction_by_type'].get(k, 0):.1%} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.data_quality.evaluate")
    parser.add_argument("--step-minutes", type=int, default=60)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    session = get_sessionmaker()()
    try:
        stays = load_stays(session)
    finally:
        session.rollback()
        session.close()
    if not stays:
        logger.error("No completed MIMIC-IV demo stays found; ingest the dataset first.")
        return 1
    views = [o for _, _, vs in stays for o in vs]
    logger.info("Evaluating %d stays (%d observations)...", len(stays), len(views))
    report = {
        "profile": DEFAULT_PROFILE.name,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "stays": len(stays),
        "value_screening": value_screening(views),
        "checkpoints": checkpoint_analysis(stays, args.step_minutes),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "mimic-demo-evaluation.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str) + "\n"
    )
    (args.out / "mimic-demo-evaluation.md").write_text(render_markdown(report))
    logger.info("Report written to %s", args.out / "mimic-demo-evaluation.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
