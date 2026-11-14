"""Alert engine CLI (aggregate output only).

python -m app.alert_engine.cli sync-live    # materialize Virtual Hospital alerts now
python -m app.alert_engine.cli rules        # print the experimental ruleset
python -m app.alert_engine.cli replay-stats # alert burden on MIMIC replay (aggregate)
"""

import argparse
import json
import sys
from collections import Counter

from sqlalchemy import select

from app.alert_engine.lifecycle import sync_live_alerts
from app.alert_engine.replay import stay_timeline
from app.alert_engine.schemas import ruleset
from app.db.session import get_sessionmaker
from app.models import IcuStay
from app.models.enums import SourceDataset
from app.replay.timeline import get_window


def replay_stats() -> dict[str, object]:
    """Raised episodes per rule and per patient-day over completed MIMIC stays."""
    by_rule: Counter[str] = Counter()
    suppressed: Counter[str] = Counter()
    days = 0.0
    with get_sessionmaker()() as session:
        stays = session.scalars(
            select(IcuStay.id).where(
                IcuStay.source_dataset == SourceDataset.MIMIC_IV_DEMO,
                IcuStay.discharge_time.is_not(None),
            )
        ).all()
        for sid in stays:
            window = get_window(session, sid)
            days += window.duration_seconds / 86400
            for ep in stay_timeline(session, window).episodes:
                if ep.raised_at is not None:
                    by_rule[ep.onset.rule_id] += 1
                elif ep.cleared_at is not None:
                    suppressed[ep.onset.rule_id] += 1
    total = sum(by_rule.values())
    return {
        "dataset": "MIMIC_IV_DEMO",
        "stays": len(stays),
        "patient_days": round(days, 1),
        "raised_episodes": total,
        "raised_per_patient_day": round(total / days, 2) if days else None,
        "by_rule_per_patient_day": {
            r: round(n / days, 2) for r, n in sorted(by_rule.items(), key=lambda x: -x[1])
        },
        "suppressed_transient_episodes": dict(suppressed),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.alert_engine.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sync-live", help="materialize Virtual Hospital alerts")
    sub.add_parser("rules", help="print the experimental ruleset")
    sub.add_parser("replay-stats", help="aggregate alert burden over MIMIC replay")
    args = parser.parse_args(argv)
    if args.command == "rules":
        print(json.dumps(ruleset().model_dump(mode="json"), indent=2))
        return 0
    if args.command == "replay-stats":
        print(json.dumps(replay_stats(), indent=2))
        return 0
    with get_sessionmaker()() as session:
        s = sync_live_alerts(session)
    print(
        f"alerts: {s.created} created ({s.recurrences} recurrences), {s.updated} updated, "
        f"{s.cleared} cleared across {s.stays} virtual stays [SIMULATED DATA]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
