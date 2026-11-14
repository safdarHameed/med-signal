"""CLI: ``python -m app.data_inspection [command] [--root PATH] [--out DIR]``.

Commands (default ``all``):
  discover     file inventory + checksum verification
  profile      per-table rows, columns, inferred types, missingness, ID counts, time ranges
  cohort       patient / admission / ICU-stay relationships
  vitals       vital-sign item mapping, coverage and data-quality characteristics
  vasopressors candidate-outcome feasibility (counts only)
  timestamps   event vs. availability time (leakage analysis)
  all          everything above

Outputs (aggregate only, deterministic, git-ignored by default):
  <out>/<command>.json and <out>/summary.md
"""

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.data_inspection.cohort import cohort_summary
from app.data_inspection.dataset import (
    DEFAULT_OUTPUT,
    DEFAULT_ROOT,
    REPO_ROOT,
    Dataset,
    discover,
    verify_checksums,
)
from app.data_inspection.profile import profile_all
from app.data_inspection.report import render_summary
from app.data_inspection.timestamps import timestamp_report
from app.data_inspection.vasopressors import vasopressor_report
from app.data_inspection.vitals import vital_sign_report

logger = logging.getLogger("medsignal.inspection")

COMMANDS: dict[str, Callable[[Dataset], Any]] = {
    "discover": lambda ds: {"files": discover(ds), "checksums": verify_checksums(ds)},
    "profile": profile_all,
    "cohort": cohort_summary,
    "vitals": vital_sign_report,
    "vasopressors": vasopressor_report,
    "timestamps": timestamp_report,
}


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def run(command: str, root: Path, out: Path) -> dict[str, Any]:
    ds = Dataset(root=root)
    names = list(COMMANDS) if command == "all" else [command]
    out.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}
    for name in names:
        logger.info("Running %s ...", name)
        results[name] = COMMANDS[name](ds)
        (out / f"{name}.json").write_text(
            json.dumps(results[name], indent=2, sort_keys=True, default=str) + "\n"
        )
    if command == "all":
        (out / "summary.md").write_text(render_summary(results, dataset=_display_path(root)))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.data_inspection",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", nargs="?", default="all", choices=[*COMMANDS, "all"])
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(os.environ.get("MIMIC_DEMO_ROOT", DEFAULT_ROOT)),
        help="Dataset root containing hosp/ and icu/ (default: data/raw/mimic-iv-demo/2.2).",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT, help="Report directory.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if not args.root.is_dir():
        logger.error("Dataset root not found: %s", args.root)
        return 1
    results = run(args.command, args.root, args.out)
    if "discover" in results:
        files = results["discover"]["files"]
        sums = results["discover"]["checksums"]
        logger.info(
            "Tables present: %d/%d (missing: %s)",
            len(files["tables"]) - len(files["missing"]),
            len(files["tables"]),
            ", ".join(files["missing"]) or "none",
        )
        if sums.get("manifest_present"):
            logger.info(
                "Checksums OK: %d, mismatched: %d, missing: %d",
                sums["ok"],
                len(sums["mismatched"]),
                len(sums["missing"]),
            )
    logger.info("Aggregate reports written to %s", _display_path(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
