"""Reconciliation of a run report against the inspection, plus database validation.

Counts are compared, never forced. ``status`` is ``match`` or ``differs``; a difference
is acceptable only when the report explains it (e.g. documented rejections).
"""

from enum import StrEnum
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ingestion.config import SOURCE_DATASET
from app.ingestion.mappings.mimic_iv_demo_v2_2 import INSPECTION_EXPECTED
from app.models import IcuStay, Observation, Patient, TreatmentEvent


def _check(name: str, expected: Any, actual: Any, note: str = "") -> dict[str, Any]:
    return {
        "check": name,
        "expected": expected,
        "actual": actual,
        "status": "match" if expected == actual else "differs",
        "note": note,
    }


def reconcile(report: dict[str, Any]) -> list[dict[str, Any]]:
    obs, trt = report["observations"], report["treatment_events"]
    exp = INSPECTION_EXPECTED
    checks = [
        _check("patients accepted vs inspection", exp["patients"], report["patients"]["accepted"]),
        _check(
            "ICU stays accepted vs inspection", exp["icu_stays"], report["icu_stays"]["accepted"]
        ),
        _check(
            "chartevents rows examined vs inspection",
            exp["chartevents_rows"],
            obs["source_rows_examined"],
        ),
        _check(
            "vital rows selected per item vs inspection",
            {str(k): v for k, v in exp["vital_rows_by_item"].items()},
            obs["selected_by_item"],
        ),
        _check(
            "vasopressor rows accepted per item vs inspection",
            {str(k): v for k, v in exp["vasopressor_rows_by_item"].items()},
            trt["by_item"],
            "Inspection counted rows with a usable start and end time.",
        ),
        _check(
            "observations: selected = accepted + rejected",
            obs["selected_rows"],
            obs["accepted"] + obs["rejected"],
        ),
        _check(
            "treatments: selected = accepted + rejected",
            trt["selected_rows"],
            trt["accepted"] + trt["rejected"],
        ),
    ]
    for key, entity in (
        ("patients", report["patients"]),
        ("icu_stays", report["icu_stays"]),
        ("observations", obs),
        ("treatment_events", trt),
    ):
        written = entity.get("inserted", entity.get("would_insert"))
        already = entity.get("skipped_already_present", entity.get("already_present"))
        if already is not None:
            checks.append(
                _check(
                    f"{key}: accepted = written + already present",
                    entity["accepted"],
                    written + already,
                )
            )
    return checks


def _pairs(result: Any) -> dict[Any, int]:
    # dict(result) would treat the Result as a mapping (it has .keys()); iterate rows.
    return {key: int(n) for key, n in result}


def validate_database(session: Session, source_report: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare database contents with a fresh source transformation (dry-run report)."""
    ds = SOURCE_DATASET

    def count(model: Any) -> int:
        return (
            session.scalar(
                select(func.count()).select_from(model).where(model.source_dataset == ds)
            )
            or 0
        )

    obs_by_item = _pairs(
        session.execute(
            select(Observation.source_item_identifier, func.count())
            .where(Observation.source_dataset == ds)
            .group_by(Observation.source_item_identifier)
        )
    )
    obs_by_method = _pairs(
        session.execute(
            select(Observation.measurement_method, func.count())
            .where(Observation.source_dataset == ds)
            .group_by(Observation.measurement_method)
        )
    )
    trt_by_med = _pairs(
        session.execute(
            select(TreatmentEvent.medication_name, func.count())
            .where(TreatmentEvent.source_dataset == ds)
            .group_by(TreatmentEvent.medication_name)
        )
    )

    def scalar(sql: str) -> int:
        return int(session.execute(text(sql), {"ds": ds.value}).scalar_one())

    checks = [
        _check("patients in database", source_report["patients"]["accepted"], count(Patient)),
        _check("ICU stays in database", source_report["icu_stays"]["accepted"], count(IcuStay)),
        _check(
            "observations in database",
            source_report["observations"]["accepted"],
            count(Observation),
        ),
        _check(
            "treatment events in database",
            source_report["treatment_events"]["accepted"],
            count(TreatmentEvent),
        ),
        _check(
            "observations by item",
            source_report["observations"]["by_item"],
            {str(k): v for k, v in sorted(obs_by_item.items())},
        ),
        _check(
            "observations by method",
            source_report["observations"]["by_method"],
            {
                str(k.value if hasattr(k, "value") else k): v
                for k, v in sorted(obs_by_method.items())
            },
        ),
        _check(
            "treatment events by medication",
            source_report["treatment_events"]["by_medication"],
            dict(sorted(trt_by_med.items())),
        ),
        _check(
            "ICU stays linked to the patient named by the source",
            0,
            scalar(
                "SELECT count(*) FROM icu_stays s JOIN patients p ON p.id = s.patient_id "
                "WHERE s.source_dataset = :ds AND p.source_dataset <> :ds"
            ),
            "Stays must belong to a patient from the same dataset.",
        ),
        _check(
            "observations attached to patients of another dataset",
            0,
            scalar(
                "SELECT count(*) FROM observations o JOIN patients p ON p.id = o.patient_id "
                "WHERE o.source_dataset = :ds AND p.source_dataset <> :ds"
            ),
        ),
        _check(
            "exposed identifiers containing a raw source identifier",
            0,
            scalar(
                "SELECT count(*) FROM patients p WHERE p.source_dataset = :ds AND ("
                "position(p.source_patient_identifier in p.patient_identifier) > 0 OR "
                "position(p.source_patient_identifier in p.display_identifier) > 0)"
            )
            + scalar(
                "SELECT count(*) FROM icu_stays s WHERE s.source_dataset = :ds AND ("
                "position(s.source_stay_identifier in s.admission_identifier) > 0 OR "
                "position(s.source_admission_identifier in s.admission_identifier) > 0)"
            ),
        ),
        _check(
            "Fahrenheit normalisation consistent with rule",
            0,
            scalar(
                "SELECT count(*) FROM observations WHERE source_dataset = :ds AND "
                "normalization_rule = 'fahrenheit_to_celsius' AND "
                "abs(normalized_value - round(((numeric_value - 32) * 5 / 9)::numeric, 2)) > 0.005"
            ),
        ),
        _check(
            "original value/unit preserved (unit = original_unit)",
            0,
            scalar(
                "SELECT count(*) FROM observations WHERE source_dataset = :ds AND "
                "unit IS DISTINCT FROM original_unit"
            ),
        ),
        _check(
            "recorded_at fallbacks match source report",
            source_report["observations"]["missing_storetime_fallback_to_charttime"],
            scalar(
                "SELECT count(*) FROM observations WHERE source_dataset = :ds AND "
                "recorded_at_is_fallback"
            ),
        ),
    ]
    return checks


def validate_stay_ownership(session: Session, stay_subject: dict[str, str]) -> dict[str, Any]:
    """Every ingested stay must belong to exactly the patient named by the source."""
    rows = session.execute(
        select(IcuStay.source_stay_identifier, Patient.source_patient_identifier)
        .join(Patient, Patient.id == IcuStay.patient_id)
        .where(IcuStay.source_dataset == SOURCE_DATASET)
    )
    wrong = sum(1 for stay, subject in rows if stay_subject.get(str(stay)) != str(subject))
    return _check("ICU stays owned by the exact source patient (mismatches)", 0, wrong)


def _plain(value: Any) -> Any:
    """Enum members compare by their string value."""
    return value.value if isinstance(value, StrEnum) else value


def compare_records(
    session: Session, expected: dict[str, dict[str, Any]], model: Any, table: str, fields: list[str]
) -> dict[str, Any]:
    """Field-by-field comparison of database rows with freshly transformed source records."""
    columns = [getattr(model, f) for f in fields]
    rows = session.execute(
        select(model.source_row_identifier, *columns).where(
            model.source_dataset == SOURCE_DATASET, model.source_table == table
        )
    )
    mismatched = missing = 0
    seen = set()
    for row_id, *values in rows:
        seen.add(row_id)
        exp = expected.get(row_id)
        if exp is None:
            mismatched += 1
            continue
        for field, value in zip(fields, values, strict=True):
            want = exp[field]
            if hasattr(want, "value") and not isinstance(want, (int, float)):
                want = want.value
            got = (
                value.value
                if hasattr(value, "value") and not isinstance(value, int | float)
                else value
            )
            if want != got:
                mismatched += 1
                break
    missing = len(set(expected) - seen)
    return _check(
        f"{table}: rows identical to source (mismatched + missing)",
        0,
        mismatched + missing,
        f"Compared {len(expected):,} records on: {', '.join(fields)}.",
    )
