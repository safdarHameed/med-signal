"""Feasibility CLI (aggregate output only; MIMIC-IV Demo only).

    python -m app.risk_prediction.cli feasibility [--no-predictors] [--no-context]
                                                  [--json PATH]

Never trains a model: training is gated on the feasibility result and is not
implemented while the gate fails.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.db.session import get_sessionmaker
from app.risk_prediction.context import analyse_context
from app.risk_prediction.feasibility import analyse

DEFAULT_RAW = Path(__file__).resolve().parents[3] / "data" / "raw" / "mimic-iv-demo" / "2.2"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.risk_prediction.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("feasibility", help="cohort, outcome and predictor feasibility report")
    f.add_argument("--no-predictors", action="store_true", help="skip predictor coverage")
    f.add_argument("--no-context", action="store_true", help="skip raw hosp-file context")
    f.add_argument("--raw-root", type=Path, default=DEFAULT_RAW)
    f.add_argument("--json", type=Path, help="also write the (aggregate) report here")
    args = parser.parse_args(argv)

    with get_sessionmaker()() as session:
        report: dict[str, Any] = analyse(session, with_predictors=not args.no_predictors)
        if not args.no_context:
            report["context"] = analyse_context(session, args.raw_root)
        session.rollback()  # read-only
    text = json.dumps(report, indent=2, default=str)
    print(text)
    if args.json:
        args.json.write_text(text + "\n")
    gate = report["gate"]
    print(
        f"\nFeasibility gate: {'PASSED' if gate['passed'] else 'NOT PASSED'} "
        f"({gate['independent_events_patients']} independent events; "
        f"{gate['required_total']} required). "
        + ("" if gate["passed"] else "No model may be trained."),
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
