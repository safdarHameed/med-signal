"""MIMIC-IV demo ingestion CLI.

    python -m app.ingestion.cli inspect              # files, checksums, dictionary mapping
    python -m app.ingestion.cli ingest --dry-run     # full transform, no writes (default)
    python -m app.ingestion.cli ingest --execute     # write (idempotent, all-or-nothing)
    python -m app.ingestion.cli validate             # database vs. source reconciliation

Reports (aggregate only) are written to data/processed/ingestion/ (git-ignored).
"""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.data_inspection.dataset import DEFAULT_ROOT
from app.db.session import get_sessionmaker
from app.ingestion.config import DEFAULT_REPORT_DIR, IngestionConfig
from app.ingestion.readers.mimic_demo import MimicDemoReader
from app.ingestion.reports.writer import write_report
from app.ingestion.services.loader import IngestionError
from app.ingestion.services.pipeline import load_cohort, preflight, run_ingestion
from app.ingestion.transformers import observations as obs_tx
from app.ingestion.transformers import treatments as trt_tx
from app.ingestion.transformers.patients import CohortResult
from app.ingestion.validators.reconcile import (
    compare_records,
    validate_database,
    validate_stay_ownership,
)
from app.models import Observation, TreatmentEvent

logger = logging.getLogger("medsignal.ingestion")


def _summary(report: dict[str, Any]) -> None:
    for key in ("patients", "icu_stays", "observations", "treatment_events"):
        entity = report.get(key, {})
        written = entity.get("inserted", entity.get("would_insert"))
        already = entity.get("skipped_already_present", entity.get("already_present"))
        logger.info(
            "%-17s accepted=%s rejected=%s %s=%s already_present=%s",
            key,
            entity.get("accepted"),
            entity.get("rejected", sum(entity.get("rejections", {}).values())),
            "inserted" if report["mode"] == "execute" else "would_insert",
            written,
            already,
        )
    differs = [c for c in report.get("reconciliation", []) if c["status"] != "match"]
    logger.info(
        "Reconciliation: %d checks, %d differ%s",
        len(report.get("reconciliation", [])),
        len(differs),
        "" if not differs else " → " + "; ".join(c["check"] for c in differs),
    )


def cmd_inspect(config: IngestionConfig) -> int:
    reader = MimicDemoReader(config.root, config.chunksize)
    try:
        pre = preflight(reader, config, execute=False)
    except IngestionError as exc:
        logger.error("%s", exc)
        return 1
    for c in pre["checksums"]:
        logger.info("%-26s present=%s checksum_verified=%s", c["file"], c["present"], c["verified"])
    logger.info("Item dictionary: %d mapped items verified", len(pre["dictionary"]))
    return 0


def cmd_ingest(config: IngestionConfig, *, execute: bool) -> int:
    reader = MimicDemoReader(config.root, config.chunksize)
    settings = get_settings()
    if execute and settings.is_production:
        logger.error("Refusing to ingest research data into ENVIRONMENT=production.")
        return 2
    name = "execute" if execute else "dry-run"
    session = get_sessionmaker()()
    try:
        report = run_ingestion(reader, config, session=session, execute=execute)
        if execute:
            session.commit()
            logger.info("Committed.")
        else:
            session.rollback()  # dry-run: never write (only reads were issued)
        report["status"] = "ok"
    except IngestionError as exc:
        session.rollback()
        logger.error("Ingestion aborted, nothing written: %s", exc)
        report = {
            "mode": name,
            "status": "failed",
            "error": str(exc),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        write_report(report, config.report_dir, name)
        return 1
    except Exception as exc:
        session.rollback()
        # No traceback/values: the message is reduced to its first line and truncated so
        # that no source data can reach the logs.
        first_line = (str(exc).splitlines() or [""])[0][:300]
        logger.error(
            "Unexpected %s; transaction rolled back, nothing written. %s",
            type(exc).__name__,
            first_line,
        )
        return 1
    finally:
        session.close()
    paths = write_report(report, config.report_dir, name)
    _summary(report)
    logger.info("Report: %s", paths[1])
    return 0


def _expected_records(
    reader: MimicDemoReader, cohort: CohortResult
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Freshly transformed source records keyed by source row identifier."""
    obs: dict[str, Any] = {}
    obs_stats = obs_tx.ObservationStats()
    for chunk in reader.chunks_with_row_numbers(
        "icu/chartevents.csv.gz", obs_tx.COLUMNS, dtype={"value": "string"}
    ):
        for rec in obs_tx.transform_observation_chunk(
            chunk, cohort.stay_subject, cohort.stay_window, obs_stats
        ):
            obs[rec["source_row_identifier"]] = rec
    trt: dict[str, Any] = {}
    trt_stats = trt_tx.TreatmentStats()
    for chunk in reader.chunks_with_row_numbers("icu/inputevents.csv.gz", trt_tx.COLUMNS):
        for rec in trt_tx.transform_treatment_chunk(chunk, cohort.stay_subject, trt_stats):
            trt[rec["source_row_identifier"]] = rec
    return obs, trt


OBSERVATION_FIELDS = [
    "observation_type",
    "numeric_value",
    "unit",
    "charted_at",
    "recorded_at",
    "recorded_at_is_fallback",
    "source_item_identifier",
    "measurement_method",
    "original_value",
    "original_unit",
    "normalized_value",
    "normalized_unit",
    "normalization_rule",
]
TREATMENT_FIELDS = [
    "source_item_identifier",
    "medication_name",
    "start_time",
    "end_time",
    "recorded_at",
    "original_rate",
    "original_unit",
    "original_amount",
    "original_amount_unit",
    "status",
    "administration_category",
    "source_order_identifier",
    "source_link_order_identifier",
]


def cmd_validate(config: IngestionConfig) -> int:
    reader = MimicDemoReader(config.root, config.chunksize)
    session = get_sessionmaker()()
    try:
        source = run_ingestion(
            reader, config, session=None, execute=False, progress=lambda _m: None
        )
        cohort = load_cohort(reader)
        expected_obs, expected_trt = _expected_records(reader, cohort)
        checks = [
            *validate_database(session, source),
            validate_stay_ownership(session, cohort.stay_subject),
            compare_records(
                session, expected_obs, Observation, obs_tx.SOURCE_TABLE, OBSERVATION_FIELDS
            ),
            compare_records(
                session, expected_trt, TreatmentEvent, trt_tx.SOURCE_TABLE, TREATMENT_FIELDS
            ),
        ]
    finally:
        session.rollback()
        session.close()
    report = {
        "mode": "validate",
        "status": "ok",
        "generated_at": source["generated_at"],
        "database": "connected",
        "database_validation": checks,
        "reconciliation": source["reconciliation"],
    }
    failed = [c for c in checks if c["status"] != "match"]
    report["status"] = "ok" if not failed else "failed"
    paths = write_report(report, config.report_dir, "validate")
    for c in checks:
        logger.info("%-8s %s", c["status"].upper(), c["check"])
    logger.info("Report: %s", paths[1])
    return 0 if not failed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="MIMIC-IV demo root (default: data/raw/mimic-iv-demo/2.2)",
    )
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inspect", help="Verify files, checksums and the item dictionary.")
    ingest = sub.add_parser("ingest", help="Dry-run (default) or execute ingestion.")
    mode = ingest.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Transform and count; no writes.")
    mode.add_argument("--execute", action="store_true", help="Write to the database.")
    sub.add_parser("validate", help="Reconcile database contents with the source files.")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s", force=True)
    config = IngestionConfig(root=args.root, report_dir=args.report_dir)
    if not config.root.is_dir():
        logger.error("Dataset root not found: %s", config.root)
        return 1
    if args.command == "inspect":
        return cmd_inspect(config)
    if args.command == "ingest":
        return cmd_ingest(config, execute=bool(args.execute))
    return cmd_validate(config)


if __name__ == "__main__":
    sys.exit(main())
