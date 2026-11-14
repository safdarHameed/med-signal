"""Ingestion pipeline: preflight -> transform -> (dry-run count | execute load) -> reconcile.

Execute mode performs all writes inside one SAVEPOINT (``session.begin_nested()``); any
error rolls everything back, and the caller commits only on success. Dry-run performs the
same reading, mapping and transformation, may *read* the database to report what is
already present, and never writes.
"""

import logging
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ingestion.config import (
    DATASET_LABEL,
    DATASET_VERSION,
    SOURCE_DATASET,
    IngestionConfig,
)
from app.ingestion.readers.mimic_demo import MimicDemoReader
from app.ingestion.services import loader
from app.ingestion.services.loader import IngestionError
from app.ingestion.transformers import observations as obs_tx
from app.ingestion.transformers import treatments as trt_tx
from app.ingestion.transformers.patients import CohortResult, transform_cohort
from app.ingestion.transformers.timestamps import (
    SOURCE_TIMEZONE_CONVENTION,
    UTC_STORAGE_LABEL_NOTE,
)
from app.ingestion.validators.dictionary import verify_item_dictionary
from app.ingestion.validators.reconcile import reconcile
from app.models import Observation, TreatmentEvent

logger = logging.getLogger("medsignal.ingestion")
Progress = Callable[[str], None]

REQUIRED_COLUMNS = {
    "hosp/patients.csv.gz": ["subject_id"],
    "hosp/admissions.csv.gz": ["subject_id", "hadm_id"],
    "icu/icustays.csv.gz": [
        "subject_id",
        "hadm_id",
        "stay_id",
        "first_careunit",
        "intime",
        "outtime",
    ],
    "icu/d_items.csv.gz": ["itemid", "label", "linksto", "unitname"],
    "icu/chartevents.csv.gz": obs_tx.COLUMNS,
    "icu/inputevents.csv.gz": trt_tx.COLUMNS,
}


@dataclass
class _Outcome:
    """Per-entity write outcome: inserted (execute) or would-insert (dry-run)."""

    inserted: int = 0
    already_present: int = 0

    def as_dict(self, execute: bool, db_state: str) -> dict[str, Any]:
        if execute:
            return {"inserted": self.inserted, "skipped_already_present": self.already_present}
        if db_state != "connected":
            return {"would_insert": self.inserted, "already_present": None}
        return {"would_insert": self.inserted, "already_present": self.already_present}


@dataclass
class _State:
    execute: bool
    session: Session | None
    present: dict[str, set[str]] = field(default_factory=dict)
    outcomes: dict[str, _Outcome] = field(
        default_factory=lambda: {
            k: _Outcome() for k in ("patients", "stays", "observations", "treatments")
        }
    )


def preflight(reader: MimicDemoReader, config: IngestionConfig, *, execute: bool) -> dict[str, Any]:
    """Checksums, required columns and dictionary verification. Raises on fatal problems."""
    checksums = [c.as_dict() for c in reader.checksums(config.source_files)]
    missing = [c["file"] for c in checksums if not c["present"]]
    if missing:
        raise IngestionError(f"Missing source files: {', '.join(missing)}")
    unverified = [c["file"] for c in checksums if not c["verified"]]
    if execute and config.require_verified_checksums and unverified:
        raise IngestionError(
            "Source checksums could not be verified against SHA256SUMS.txt for: "
            + ", ".join(unverified)
            + ". Row-number identifiers require the exact published files."
        )
    column_problems = {
        f: miss for f, cols in REQUIRED_COLUMNS.items() if (miss := reader.missing_columns(f, cols))
    }
    if column_problems:
        raise IngestionError(f"Required columns missing: {column_problems}")
    dictionary = verify_item_dictionary(reader.read("icu/d_items.csv.gz"))
    bad = [d for d in dictionary if not d["ok"]]
    if bad:
        raise IngestionError(f"Item dictionary does not match the verified mapping: {bad}")
    return {"checksums": checksums, "unverified_checksums": unverified, "dictionary": dictionary}


def load_cohort(reader: MimicDemoReader) -> CohortResult:
    return transform_cohort(
        reader.read("hosp/patients.csv.gz", ["subject_id"]),
        reader.read("hosp/admissions.csv.gz", ["subject_id", "hadm_id"]),
        reader.read(
            "icu/icustays.csv.gz",
            ["subject_id", "hadm_id", "stay_id", "first_careunit", "intime", "outtime"],
        ),
    )


def _batches(records: list[dict[str, Any]], size: int) -> Iterator[list[dict[str, Any]]]:
    for i in range(0, len(records), size):
        yield records[i : i + size]


def _count_dry_run(state: _State, name: str, ids: list[str]) -> None:
    known = state.present.get(name, set())
    already = sum(1 for i in ids if i in known)
    state.outcomes[name].already_present += already
    state.outcomes[name].inserted += len(ids) - already


def _write_rows(
    state: _State,
    name: str,
    records: list[dict[str, Any]],
    stays_map: dict[str, tuple[uuid.UUID, uuid.UUID]],
    batch_size: int,
) -> None:
    if not state.execute:
        _count_dry_run(state, name, [r["source_row_identifier"] for r in records])
        return
    assert state.session is not None
    load = loader.load_observations if name == "observations" else loader.load_treatments
    for part in _batches(records, batch_size):
        inserted = load(state.session, part, stays_map)
        state.outcomes[name].inserted += inserted
        state.outcomes[name].already_present += len(part) - inserted


def run_ingestion(
    reader: MimicDemoReader,
    config: IngestionConfig,
    *,
    session: Session | None,
    execute: bool,
    progress: Progress | None = None,
) -> dict[str, Any]:
    if execute and session is None:
        raise IngestionError("Execute mode requires a database session.")
    say = progress or logger.info
    started = time.monotonic()

    pre = preflight(reader, config, execute=execute)
    say(f"Preflight OK: {len(pre['checksums'])} files checked, item dictionary verified.")
    cohort = load_cohort(reader)
    say(f"Cohort: {len(cohort.patients)} patients and {len(cohort.stays)} ICU stays mapped.")

    state = _State(execute=execute, session=session)
    db_state = "unavailable"
    if session is not None:
        try:
            state.present = {
                "patients": set(loader.existing_patients(session)),
                "stays": set(loader.existing_stays(session)),
                "observations": loader.existing_source_rows(
                    session, Observation, obs_tx.SOURCE_TABLE
                ),
                "treatments": loader.existing_source_rows(
                    session, TreatmentEvent, trt_tx.SOURCE_TABLE
                ),
            }
            db_state = "connected"
        except Exception as exc:
            if execute:
                raise
            logger.warning("Database unavailable for dry-run comparison (%s).", type(exc).__name__)

    obs_stats, trt_stats = obs_tx.ObservationStats(), trt_tx.TreatmentStats()

    def process() -> None:
        stays_map: dict[str, tuple[uuid.UUID, uuid.UUID]] = {}
        if execute:
            assert session is not None
            p_ins = loader.load_patients(session, cohort.patients)
            state.outcomes["patients"] = _Outcome(p_ins, len(cohort.patients) - p_ins)
            s_ins = loader.load_stays(session, cohort.stays)
            state.outcomes["stays"] = _Outcome(s_ins, len(cohort.stays) - s_ins)
            stays_map = loader.existing_stays(session)
        else:
            _count_dry_run(
                state, "patients", [p["source_patient_identifier"] for p in cohort.patients]
            )
            _count_dry_run(state, "stays", [s["source_stay_identifier"] for s in cohort.stays])

        for chunk in reader.chunks_with_row_numbers(
            "icu/chartevents.csv.gz", obs_tx.COLUMNS, dtype={"value": "string"}
        ):
            records = obs_tx.transform_observation_chunk(
                chunk, cohort.stay_subject, cohort.stay_window, obs_stats
            )
            _write_rows(state, "observations", records, stays_map, config.batch_size)
            say(
                f"chartevents: {obs_stats.source_rows_examined:,} rows examined, "
                f"{obs_stats.accepted:,} vital observations accepted"
            )

        for chunk in reader.chunks_with_row_numbers("icu/inputevents.csv.gz", trt_tx.COLUMNS):
            records = trt_tx.transform_treatment_chunk(chunk, cohort.stay_subject, trt_stats)
            _write_rows(state, "treatments", records, stays_map, config.batch_size)
        say(
            f"inputevents: {trt_stats.source_rows_examined:,} rows examined, "
            f"{trt_stats.accepted:,} vasopressor events accepted"
        )

    if execute:
        assert session is not None
        with session.begin_nested():  # all-or-nothing
            process()
    else:
        process()

    stays_per_patient = Counter(cohort.stay_subject.values())
    report: dict[str, Any] = {
        "mode": "execute" if execute else "dry-run",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "duration_seconds": round(time.monotonic() - started, 1),
        "dataset": {
            "source_dataset": SOURCE_DATASET.value,
            "version": DATASET_VERSION,
            "label": DATASET_LABEL,
            "timestamp_convention": SOURCE_TIMEZONE_CONVENTION,
        },
        "database": db_state,
        "preflight": pre,
        "patients": {
            "source_rows": cohort.source_patient_rows,
            "accepted": len(cohort.patients),
            "rejections": dict(cohort.patient_rejections),
            **state.outcomes["patients"].as_dict(execute, db_state),
        },
        "icu_stays": {
            "source_rows": cohort.source_stay_rows,
            "accepted": len(cohort.stays),
            "rejections": dict(cohort.stay_rejections),
            "patients_with_multiple_stays": sum(1 for n in stays_per_patient.values() if n > 1),
            "max_stays_per_patient": max(stays_per_patient.values(), default=0),
            **state.outcomes["stays"].as_dict(execute, db_state),
        },
        "observations": {
            **obs_stats.as_dict(),
            **state.outcomes["observations"].as_dict(execute, db_state),
        },
        "treatment_events": {
            **trt_stats.as_dict(),
            **state.outcomes["treatments"].as_dict(execute, db_state),
        },
    }
    report["timestamp_semantics"] = timestamp_semantics(obs_stats, trt_stats)
    report["reconciliation"] = reconcile(report)
    return report


def timestamp_semantics(
    obs_stats: obs_tx.ObservationStats, trt_stats: trt_tx.TreatmentStats
) -> dict[str, Any]:
    """Source-to-stored timestamp mapping vs. *derived* effective availability.

    Stored columns hold the original source values unchanged. Effective availability is
    never stored; it is computed at query time by the model expressions named below.
    """
    return {
        "storage_convention": UTC_STORAGE_LABEL_NOTE,
        "observations": {
            "source_to_stored": {"charttime": "charted_at", "storetime": "recorded_at"},
            "stored_values": "original source timestamps, unchanged",
            "effective_availability": {
                "rule": "GREATEST(charted_at, COALESCE(recorded_at, charted_at))",
                "implementation": "Observation.available_at_expression()",
                "stored": False,
            },
            "effective_availability_differs_from_recorded_at": (
                obs_stats.effective_availability_differs
            ),
            "recorded_at_before_charted_at": obs_stats.stored_before_charted,
            "missing_storetime_fallbacks": obs_stats.recorded_at_fallback,
        },
        "treatment_events": {
            "source_to_stored": {
                "starttime": "start_time",
                "endtime": "end_time",
                "storetime": "recorded_at",
            },
            "stored_values": "original source timestamps, unchanged",
            "effective_availability": {
                "rule": "GREATEST(start_time, COALESCE(recorded_at, start_time))",
                "implementation": "TreatmentEvent.available_at_expression()",
                "stored": False,
            },
            "recorded_at_before_start_time": trt_stats.recorded_before_start,
            "effective_availability_differs_from_recorded_at": (
                trt_stats.effective_availability_differs
            ),
            "missing_storetime": trt_stats.missing_storetime,
        },
    }
