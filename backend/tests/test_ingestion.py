"""MIMIC-IV demo ingestion tests using small SYNTHETIC CSV fixtures.

Fixture identifiers (subjects 90001/90002, admissions 8000x, stays 7000x) and values are
fabricated. The real dataset is never needed.
"""

import gzip
import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.devtools.seed import reset_seed_data
from app.ingestion.config import IngestionConfig
from app.ingestion.mappings.mimic_iv_demo_v2_2 import VASOPRESSOR_ITEMS, VITAL_ITEMS
from app.ingestion.readers.mimic_demo import ROW_NUMBER, MimicDemoReader
from app.ingestion.services import loader
from app.ingestion.services.loader import IngestionError
from app.ingestion.services.pipeline import load_cohort, run_ingestion
from app.ingestion.transformers import observations as obs_tx
from app.ingestion.transformers.units import fahrenheit_to_celsius, normalize
from app.ingestion.validators.reconcile import compare_records
from app.models import IcuStay, Observation, Patient, TreatmentEvent
from app.models.enums import MeasurementMethod, SourceDataset
from tests.factories import make_observation, make_patient, make_stay

RAW_IDS = ("90001", "90002", "80001", "80002", "80003", "70001", "70002", "70003")


# --- Fixture dataset -----------------------------------------------------------------


def _write(root: Path, rel: str, df: pd.DataFrame) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="") as fh:
        df.to_csv(fh, index=False)


def _manifest(root: Path) -> None:
    lines = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()} {p.relative_to(root)}"
        for p in sorted(root.rglob("*.csv.gz"))
    ]
    (root / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")


def _chart(
    subject: int, stay: int, t: str, store: str | None, item: int, value: Any, unit: str | None
) -> dict[str, Any]:
    return {
        "subject_id": subject,
        "hadm_id": 0,
        "stay_id": stay,
        "caregiver_id": 1,
        "charttime": t,
        "storetime": store,
        "itemid": item,
        "value": None if value is None else str(value),
        "valuenum": value,
        "valueuom": unit,
        "warning": 0,
    }


CHART_ROWS = [
    # stay 70001 (patient 90001, first stay)
    _chart(90001, 70001, "2150-01-01 02:00:00", "2150-01-01 02:20:00", 220045, 88, "bpm"),
    _chart(
        90001, 70001, "2150-01-01 02:00:00", "2150-01-01 01:58:00", 220179, 120, "mmHg"
    ),  # stored early
    _chart(90001, 70001, "2150-01-01 02:00:00", "2150-01-01 02:21:00", 220050, 118, "mmHg"),
    _chart(90001, 70001, "2150-01-01 02:00:00", None, 223761, 98.6, "°F"),  # no storetime
    _chart(90001, 70001, "2150-01-01 03:00:00", "2150-01-01 03:05:00", 223762, 37.2, "°C"),
    _chart(90001, 70001, "2150-01-01 03:00:00", "2150-01-01 03:05:00", 220046, 120, "bpm"),  # alarm
    _chart(90001, 70001, "2150-01-01 04:00:00", "2150-01-01 04:01:00", 220210, None, "insp/min"),
    _chart(90001, 70001, "2150-01-01 04:00:00", "2150-01-01 04:01:00", 220277, 97, None),
    # stay 70002 (patient 90001, second stay)
    _chart(90001, 70002, "2150-01-05 01:00:00", "2150-01-05 01:10:00", 220045, 72, "bpm"),
    # stay 70003 (patient 90002); one row claims the wrong subject
    _chart(90002, 70003, "2150-02-01 02:00:00", "2150-02-01 02:30:00", 220181, 75, "mmHg"),
    _chart(90001, 70003, "2150-02-01 03:00:00", "2150-02-01 03:30:00", 220045, 80, "bpm"),
    # unknown stay
    _chart(90002, 79999, "2150-02-01 04:00:00", "2150-02-01 04:30:00", 220045, 81, "bpm"),
]


def make_dataset(root: Path, *, manifest: bool = True) -> Path:
    _write(root, "hosp/patients.csv.gz", pd.DataFrame({"subject_id": [90002, 90001]}))
    _write(
        root,
        "hosp/admissions.csv.gz",
        pd.DataFrame({"subject_id": [90001, 90001, 90002], "hadm_id": [80001, 80002, 80003]}),
    )
    _write(
        root,
        "icu/icustays.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90001, 90001, 90002],
                "hadm_id": [80002, 80001, 80003],
                "stay_id": [70002, 70001, 70003],
                "first_careunit": ["MICU", "SICU", "CCU"],
                "last_careunit": ["MICU", "SICU", "CCU"],
                "intime": ["2150-01-05 00:00:00", "2150-01-01 01:00:00", "2150-02-01 01:00:00"],
                "outtime": ["2150-01-06 00:00:00", "2150-01-02 01:00:00", "2150-02-03 01:00:00"],
                "los": [1.0, 1.0, 2.0],
            }
        ),
    )
    items = (
        [
            {
                "itemid": v.itemid,
                "label": v.expected_label,
                "linksto": "chartevents",
                "unitname": v.expected_unit,
            }
            for v in VITAL_ITEMS.values()
        ]
        + [
            {
                "itemid": m.itemid,
                "label": m.expected_label,
                "linksto": "inputevents",
                "unitname": "mg",
            }
            for m in VASOPRESSOR_ITEMS.values()
        ]
        + [
            {
                "itemid": 220046,
                "label": "Heart rate Alarm - High",
                "linksto": "chartevents",
                "unitname": "bpm",
            },
            {"itemid": 221653, "label": "Dobutamine", "linksto": "inputevents", "unitname": "mg"},
        ]
    )
    _write(root, "icu/d_items.csv.gz", pd.DataFrame(items))
    _write(root, "icu/chartevents.csv.gz", pd.DataFrame(CHART_ROWS))
    _write(
        root,
        "icu/inputevents.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90002, 90002, 90002],
                "hadm_id": [80003] * 3,
                "stay_id": [70003] * 3,
                "starttime": ["2150-02-01 09:00:00", "2150-02-01 10:00:00", "2150-02-01 09:00:00"],
                "endtime": ["2150-02-01 10:00:00", "2150-02-01 12:00:00", "2150-02-01 09:30:00"],
                "storetime": ["2150-02-01 09:05:00", "2150-02-01 09:58:00", "2150-02-01 09:01:00"],
                "itemid": [221906, 221906, 221653],
                "amount": [0.3, 0.6, 1.0],
                "amountuom": ["mg", "mg", "mg"],
                "rate": [0.05, 0.08, 2.5],
                "rateuom": ["mcg/kg/min", "mcg/kg/min", "mcg/kg/min"],
                "orderid": [501, 502, 503],
                "linkorderid": [500, 500, 503],
                "statusdescription": ["ChangeDose/Rate", "FinishedRunning", "FinishedRunning"],
                "ordercategorydescription": ["Continuous Med"] * 3,
            }
        ),
    )
    if manifest:
        _manifest(root)
    return root


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    return make_dataset(tmp_path / "mimic")


def config(root: Path, **kw: Any) -> IngestionConfig:
    return IngestionConfig(root=root, report_dir=root / "reports", chunksize=3, **kw)


def ingest(session: Session, root: Path, *, execute: bool = True, **kw: Any) -> dict[str, Any]:
    reader = MimicDemoReader(root, chunksize=3)
    return run_ingestion(
        reader, config(root, **kw), session=session, execute=execute, progress=lambda _m: None
    )


def mimic_count(session: Session, model: Any) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.source_dataset == SourceDataset.MIMIC_IV_DEMO)
        )
        or 0
    )


# --- Units -------------------------------------------------------------------------


def test_temperature_conversion_rules() -> None:
    assert fahrenheit_to_celsius(98.6) == 37.0
    assert fahrenheit_to_celsius(32) == 0.0
    assert normalize(98.6, "°F", "°F").rule == "fahrenheit_to_celsius"
    assert normalize(37.2, "°C", "°C") == normalize(37.2, "°C", "°C")
    assert normalize(37.2, "°C", "°C").rule == "identity"
    # Unexpected or missing units are never converted or guessed.
    assert normalize(98.6, "°C", "°F").value is None
    assert normalize(98.6, None, "°F").value is None


def test_row_numbers_continue_across_chunks(dataset: Path) -> None:
    reader = MimicDemoReader(dataset, chunksize=3)
    numbers = [
        n
        for c in reader.chunks_with_row_numbers("icu/chartevents.csv.gz", obs_tx.COLUMNS)
        for n in c[ROW_NUMBER]
    ]
    assert numbers == list(range(1, len(CHART_ROWS) + 1))


# --- Dry-run -----------------------------------------------------------------------


def test_dry_run_reports_and_writes_nothing(db_session: Session, dataset: Path) -> None:
    before = [mimic_count(db_session, m) for m in (Patient, IcuStay, Observation, TreatmentEvent)]
    report = ingest(db_session, dataset, execute=False)
    after = [mimic_count(db_session, m) for m in (Patient, IcuStay, Observation, TreatmentEvent)]
    assert before == after == [0, 0, 0, 0]
    assert report["mode"] == "dry-run"
    assert report["patients"]["would_insert"] == 2
    assert report["icu_stays"]["would_insert"] == 3
    obs = report["observations"]
    assert obs["source_rows_examined"] == len(CHART_ROWS)
    assert obs["accepted"] == 7
    assert obs["rejections"] == {
        "missing_numeric_value": 1,
        "missing_unit": 1,
        "subject_stay_mismatch": 1,
        "unknown_stay": 1,
    }
    assert obs["selected_rows"] == len(CHART_ROWS) - 1  # alarm item not selected
    assert obs["missing_storetime_fallback_to_charttime"] == 1
    assert report["treatment_events"]["accepted"] == 2  # dobutamine not selected


def test_dry_run_without_database(dataset: Path) -> None:
    report = run_ingestion(
        MimicDemoReader(dataset),
        config(dataset),
        session=None,
        execute=False,
        progress=lambda _m: None,
    )
    assert report["database"] == "unavailable"
    assert report["observations"]["would_insert"] == 7


# --- Execute: mapping --------------------------------------------------------------


def test_patients_and_multiple_stays(db_session: Session, dataset: Path) -> None:
    ingest(db_session, dataset)
    patients = {
        p.source_patient_identifier: p
        for p in db_session.scalars(
            select(Patient).where(Patient.source_dataset == SourceDataset.MIMIC_IV_DEMO)
        )
    }
    assert patients["90001"].display_identifier == "MIMIC-DEMO-001"  # ranked by subject_id
    assert patients["90002"].display_identifier == "MIMIC-DEMO-002"
    assert patients["90001"].patient_identifier == "MIMIC-IV-DEMO-P001"
    stays = db_session.scalars(
        select(IcuStay)
        .where(IcuStay.patient_id == patients["90001"].id)
        .order_by(IcuStay.admission_time)
    ).all()
    assert [
        (s.source_stay_identifier, s.admission_identifier, s.source_admission_identifier)
        for s in stays
    ] == [("70001", "MIMIC-DEMO-001-S1", "80001"), ("70002", "MIMIC-DEMO-001-S2", "80002")]
    assert stays[0].unit_name == "SICU"
    assert stays[0].admission_time == datetime(2150, 1, 1, 1, 0, tzinfo=UTC)


def _obs(session: Session, item: int) -> list[Observation]:
    return list(
        session.scalars(
            select(Observation)
            .where(Observation.source_item_identifier == str(item))
            .order_by(Observation.charted_at)
        )
    )


def test_observation_mapping_methods_units_and_timestamps(
    db_session: Session, dataset: Path
) -> None:
    ingest(db_session, dataset)
    nibp, art = _obs(db_session, 220179)[0], _obs(db_session, 220050)[0]
    assert nibp.observation_type == art.observation_type == "SYSTOLIC_BLOOD_PRESSURE"
    assert nibp.measurement_method == MeasurementMethod.NON_INVASIVE
    assert art.measurement_method == MeasurementMethod.ARTERIAL
    assert _obs(db_session, 220045)[0].measurement_method == MeasurementMethod.UNKNOWN

    temp_f = _obs(db_session, 223761)[0]
    assert (temp_f.numeric_value, temp_f.unit) == (98.6, "°F")
    assert (temp_f.original_value, temp_f.original_unit) == ("98.6", "°F")
    assert (temp_f.normalized_value, temp_f.normalized_unit) == (37.0, "°C")
    assert temp_f.normalization_rule == "fahrenheit_to_celsius"
    assert temp_f.recorded_at == temp_f.charted_at and temp_f.recorded_at_is_fallback
    temp_c = _obs(db_session, 223762)[0]
    assert (temp_c.normalized_value, temp_c.normalization_rule) == (37.2, "identity")

    hr = _obs(db_session, 220045)[0]
    assert hr.charted_at == datetime(2150, 1, 1, 2, 0, tzinfo=UTC)
    assert hr.recorded_at == datetime(2150, 1, 1, 2, 20, tzinfo=UTC)
    assert not hr.recorded_at_is_fallback
    assert hr.source == "mimic-iv-demo-2.2:chartevents"
    assert hr.source_table == "icu/chartevents" and hr.source_row_identifier == "1"
    assert hr.source_reference == "itemid:220045"  # non-identifying


def test_treatment_event_mapping(db_session: Session, dataset: Path) -> None:
    ingest(db_session, dataset)
    events = db_session.scalars(select(TreatmentEvent).order_by(TreatmentEvent.start_time)).all()
    assert [e.medication_name for e in events] == ["Norepinephrine", "Norepinephrine"]
    first = events[0]
    assert (first.original_rate, first.original_unit) == (0.05, "mcg/kg/min")
    assert (first.original_amount, first.original_amount_unit) == (0.3, "mg")
    assert first.status == "ChangeDose/Rate" and first.administration_category == "Continuous Med"
    assert (first.source_order_identifier, first.source_link_order_identifier) == ("501", "500")
    assert first.start_time == datetime(2150, 2, 1, 9, 0, tzinfo=UTC)
    assert first.recorded_at == datetime(2150, 2, 1, 9, 5, tzinfo=UTC)
    assert first.source_item_identifier == "221906"


# --- Execute: idempotency, safety, rollback -----------------------------------------


def test_repeat_ingestion_is_idempotent(db_session: Session, dataset: Path) -> None:
    first = ingest(db_session, dataset)
    counts = [mimic_count(db_session, m) for m in (Patient, IcuStay, Observation, TreatmentEvent)]
    second = ingest(db_session, dataset)
    assert counts == [2, 3, 7, 2]
    assert [
        mimic_count(db_session, m) for m in (Patient, IcuStay, Observation, TreatmentEvent)
    ] == counts
    assert first["observations"]["inserted"] == 7
    assert second["observations"]["inserted"] == 0
    assert second["observations"]["skipped_already_present"] == 7
    # Internal consistency checks hold (inspection-count checks only apply to the real data).
    internal = [c for c in second["reconciliation"] if "vs inspection" not in c["check"]]
    assert internal and all(c["status"] == "match" for c in internal)


def test_duplicate_source_record_is_rejected_by_database(
    db_session: Session, dataset: Path
) -> None:
    ingest(db_session, dataset)
    existing = _obs(db_session, 220045)[0]
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(
            Observation(
                patient_id=existing.patient_id,
                icu_stay_id=existing.icu_stay_id,
                observation_type=existing.observation_type,
                numeric_value=1,
                unit="bpm",
                charted_at=existing.charted_at,
                source="x",
                source_dataset=SourceDataset.MIMIC_IV_DEMO,
                source_table="icu/chartevents",
                source_row_identifier=existing.source_row_identifier,
            )
        )
        db_session.flush()


def test_failure_rolls_back_everything(
    db_session: Session, dataset: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: Any, **_k: Any) -> int:
        raise RuntimeError("simulated failure during treatment load")

    monkeypatch.setattr(loader, "load_treatments", boom)
    with pytest.raises(RuntimeError):
        ingest(db_session, dataset)
    assert [
        mimic_count(db_session, m) for m in (Patient, IcuStay, Observation, TreatmentEvent)
    ] == [0, 0, 0, 0]


def test_synthetic_records_preserved_and_separated(db_session: Session, dataset: Path) -> None:
    synthetic = make_patient(
        db_session, patient_identifier="SYN-DEMO-SUBJ-999", display_identifier="DEMO-999"
    )
    ingest(db_session, dataset)
    db_session.refresh(synthetic)
    assert synthetic.source_dataset == SourceDataset.SYNTHETIC_DEMO
    # The seed reset removes only seed-owned records, never MIMIC records.
    assert reset_seed_data(db_session) == 1
    assert mimic_count(db_session, Patient) == 2


def test_dictionary_mismatch_aborts(db_session: Session, tmp_path: Path) -> None:
    root = make_dataset(tmp_path / "bad", manifest=False)
    d = pd.read_csv(root / "icu/d_items.csv.gz")
    d.loc[d["itemid"] == 220050, "label"] = "Something else"
    _write(root, "icu/d_items.csv.gz", d)
    _manifest(root)
    with pytest.raises(IngestionError, match="dictionary"):
        ingest(db_session, root)
    assert mimic_count(db_session, Patient) == 0


def test_execute_requires_verified_checksums(db_session: Session, tmp_path: Path) -> None:
    root = make_dataset(tmp_path / "nosums", manifest=False)
    with pytest.raises(IngestionError, match="checksums"):
        ingest(db_session, root)
    report = ingest(db_session, root, execute=False)  # dry-run still allowed, reported
    assert report["preflight"]["unverified_checksums"]


def test_missing_columns_abort(db_session: Session, tmp_path: Path) -> None:
    root = make_dataset(tmp_path / "cols", manifest=False)
    _write(root, "icu/chartevents.csv.gz", pd.DataFrame(CHART_ROWS).drop(columns=["storetime"]))
    _manifest(root)
    with pytest.raises(IngestionError, match="columns"):
        ingest(db_session, root, execute=False)


def test_compare_records_detects_tampering(db_session: Session, dataset: Path) -> None:
    ingest(db_session, dataset)
    reader = MimicDemoReader(dataset, chunksize=3)
    cohort = load_cohort(reader)
    stats = obs_tx.ObservationStats()
    expected = {
        r["source_row_identifier"]: r
        for c in reader.chunks_with_row_numbers(
            "icu/chartevents.csv.gz", obs_tx.COLUMNS, dtype={"value": "string"}
        )
        for r in obs_tx.transform_observation_chunk(
            c, cohort.stay_subject, cohort.stay_window, stats
        )
    }
    fields = ["numeric_value", "unit", "charted_at", "recorded_at", "measurement_method"]
    ok = compare_records(db_session, expected, Observation, "icu/chartevents", fields)
    assert ok["status"] == "match"
    db_session.execute(
        update(Observation)
        .where(Observation.source_row_identifier == "1")
        .values(numeric_value=999)
    )
    bad = compare_records(db_session, expected, Observation, "icu/chartevents", fields)
    assert bad["status"] == "differs" and bad["actual"] == 1


# --- API exposure & availability -------------------------------------------------------


def test_api_never_exposes_raw_source_identifiers(
    db_client: TestClient, db_session: Session, dataset: Path
) -> None:
    ingest(db_session, dataset)
    body = db_client.get("/api/v1/patients", params={"search": "MIMIC-DEMO"}).text
    patient_id = db_client.get("/api/v1/patients").json()["items"][0]["id"]
    texts = [
        body,
        db_client.get(f"/api/v1/patients/{patient_id}").text,
        db_client.get(f"/api/v1/patients/{patient_id}/observations/latest").text,
    ]
    for stay in db_client.get(f"/api/v1/patients/{patient_id}/stays").json():
        texts.append(db_client.get(f"/api/v1/stays/{stay['id']}/observations").text)
    joined = "".join(texts)
    assert "MIMIC_IV_DEMO" in joined and "ARTERIAL" in joined
    for raw in RAW_IDS:
        assert raw not in joined, raw


def test_availability_never_precedes_charttime(
    db_client: TestClient, db_session: Session, dataset: Path
) -> None:
    ingest(db_session, dataset)
    hr = _obs(db_session, 220045)[0]
    # Simulate a source row stored before its charttime (seen in MIMIC).
    hr.recorded_at = datetime(2150, 1, 1, 1, 50, tzinfo=UTC)
    db_session.flush()
    url = f"/api/v1/patients/{hr.patient_id}/observations/latest"
    before_chart = db_client.get(url, params={"as_of": "2150-01-01T01:55:00Z"}).json()
    assert before_chart["observations"]["HEART_RATE"] is None
    at_chart = db_client.get(url, params={"as_of": "2150-01-01T02:00:00Z"}).json()
    assert at_chart["observations"]["HEART_RATE"]["id"] == str(hr.id)


# --- Timestamp semantics (Task 06.1) -------------------------------------------------


def test_report_timestamp_semantics(dataset: Path) -> None:
    report = run_ingestion(
        MimicDemoReader(dataset),
        config(dataset),
        session=None,
        execute=False,
        progress=lambda _m: None,
    )
    sem = report["timestamp_semantics"]
    assert "storage label only" in sem["storage_convention"]
    assert "storage label only" in report["dataset"]["timestamp_convention"]
    obs, trt = sem["observations"], sem["treatment_events"]
    assert obs["source_to_stored"] == {"charttime": "charted_at", "storetime": "recorded_at"}
    assert obs["effective_availability"]["stored"] is False
    assert obs["effective_availability"]["rule"] == (
        "GREATEST(charted_at, COALESCE(recorded_at, charted_at))"
    )
    assert obs["effective_availability_differs_from_recorded_at"] == 1
    assert obs["recorded_at_before_charted_at"] == 1
    assert obs["missing_storetime_fallbacks"] == 1
    assert trt["source_to_stored"] == {
        "starttime": "start_time",
        "endtime": "end_time",
        "storetime": "recorded_at",
    }
    assert trt["effective_availability"]["rule"] == (
        "GREATEST(start_time, COALESCE(recorded_at, start_time))"
    )
    assert trt["recorded_at_before_start_time"] == 1
    assert trt["effective_availability_differs_from_recorded_at"] == 1


def test_inverted_source_timestamps_are_stored_unchanged(
    db_session: Session, dataset: Path
) -> None:
    ingest(db_session, dataset)
    nibp = _obs(db_session, 220179)[0]
    assert nibp.recorded_at == datetime(2150, 1, 1, 1, 58, tzinfo=UTC)  # not clamped
    assert nibp.charted_at == datetime(2150, 1, 1, 2, 0, tzinfo=UTC)
    early = db_session.scalars(
        select(TreatmentEvent).where(TreatmentEvent.source_order_identifier == "502")
    ).one()
    assert early.recorded_at == datetime(2150, 2, 1, 9, 58, tzinfo=UTC)
    assert early.start_time == datetime(2150, 2, 1, 10, 0, tzinfo=UTC)


T_START = datetime(2150, 3, 1, 10, 0, tzinfo=UTC)


def _treatment(
    session: Session, stay: IcuStay, row: str, recorded: datetime | None
) -> TreatmentEvent:
    event = TreatmentEvent(
        patient_id=stay.patient_id,
        icu_stay_id=stay.id,
        source_dataset=SourceDataset.MIMIC_IV_DEMO,
        source_table="test",
        source_row_identifier=row,
        source_item_identifier="221906",
        medication_name="Norepinephrine",
        start_time=T_START,
        recorded_at=recorded,
    )
    session.add(event)
    session.flush()
    return event


def test_treatment_availability_expression(db_session: Session) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    normal = _treatment(db_session, stay, "n", T_START + timedelta(minutes=5))
    inverted = _treatment(db_session, stay, "i", T_START - timedelta(minutes=10))
    missing = _treatment(db_session, stay, "m", None)

    rows = dict(
        db_session.execute(
            select(TreatmentEvent.id, TreatmentEvent.available_at_expression()).where(
                TreatmentEvent.source_table == "test"
            )
        )
        .tuples()
        .all()
    )
    assert rows[normal.id] == T_START + timedelta(minutes=5)  # recorded after start
    assert rows[inverted.id] == T_START  # never before start
    assert rows[missing.id] == T_START  # falls back to start

    # Usable as a filter, and stored values are untouched.
    visible = set(
        db_session.scalars(
            select(TreatmentEvent.id).where(
                TreatmentEvent.source_table == "test",
                TreatmentEvent.available_at_expression() <= T_START,
            )
        )
    )
    assert visible == {inverted.id, missing.id}
    db_session.expire_all()
    stored_inverted = db_session.get(TreatmentEvent, inverted.id)
    stored_missing = db_session.get(TreatmentEvent, missing.id)
    assert stored_inverted is not None and stored_missing is not None
    assert stored_inverted.recorded_at == T_START - timedelta(minutes=10)  # not clamped
    assert stored_missing.recorded_at is None


def test_observation_availability_expression(db_session: Session) -> None:
    patient = make_patient(db_session)
    stay = make_stay(db_session, patient)
    cases = {
        "normal": make_observation(
            db_session, stay, charted_at=T_START, recorded_at=T_START + timedelta(minutes=3)
        ),
        "inverted": make_observation(
            db_session, stay, charted_at=T_START, recorded_at=T_START - timedelta(minutes=2)
        ),
        "missing": make_observation(db_session, stay, charted_at=T_START, recorded_at=None),
    }
    rows = dict(
        db_session.execute(
            select(Observation.id, Observation.available_at_expression()).where(
                Observation.id.in_([o.id for o in cases.values()])
            )
        )
        .tuples()
        .all()
    )
    assert rows[cases["normal"].id] == T_START + timedelta(minutes=3)
    assert rows[cases["inverted"].id] == T_START
    assert rows[cases["missing"].id] == T_START
