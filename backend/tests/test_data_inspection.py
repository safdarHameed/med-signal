"""Tests for the MIMIC-IV demo inspection tooling, using tiny SYNTHETIC fixtures.

The real dataset is never required: fixtures are a handful of fabricated rows in the
same file layout (gzip CSV), written to a temporary directory.
"""

import gzip
import hashlib
import json
from pathlib import Path

import pandas as pd

from app.data_inspection.__main__ import main, run
from app.data_inspection.cohort import cohort_summary
from app.data_inspection.dataset import Dataset, discover, verify_checksums
from app.data_inspection.profile import profile_table
from app.data_inspection.timestamps import lag_profile
from app.data_inspection.vasopressors import vasopressor_report
from app.data_inspection.vitals import vital_sign_report


def _write(root: Path, rel: str, df: pd.DataFrame) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="") as fh:
        df.to_csv(fh, index=False)


def make_fixture(root: Path) -> Path:
    """Two synthetic patients, three stays, a few vitals and one vasopressor infusion."""
    _write(
        root,
        "hosp/patients.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90001, 90002],
                "gender": ["F", "M"],
                "anchor_age": [50, 60],
                "anchor_year": [2150, 2150],
                "anchor_year_group": ["x", "x"],
                "dod": [None, None],
            }
        ),
    )
    _write(
        root,
        "hosp/admissions.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90001, 90002],
                "hadm_id": [80010, 80020],
                "admittime": ["2150-01-01 00:00:00", "2150-02-01 00:00:00"],
                "dischtime": ["2150-01-10 00:00:00", "2150-02-10 00:00:00"],
                "deathtime": [None, None],
                "admission_type": ["URGENT", "ELECTIVE"],
                "edregtime": [None, None],
                "edouttime": [None, None],
            }
        ),
    )
    _write(
        root,
        "icu/icustays.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90001, 90001, 90002],
                "hadm_id": [80010, 80010, 80020],
                "stay_id": [70100, 70101, 70200],
                "first_careunit": ["MICU", "MICU", "SICU"],
                "last_careunit": ["MICU", "SICU", "SICU"],
                "intime": ["2150-01-01 01:00:00", "2150-01-05 00:00:00", "2150-02-01 01:00:00"],
                "outtime": ["2150-01-02 01:00:00", "2150-01-06 00:00:00", "2150-02-03 01:00:00"],
                "los": [1.0, 1.0, 2.0],
            }
        ),
    )
    _write(
        root,
        "icu/d_items.csv.gz",
        pd.DataFrame(
            {
                "itemid": [220045, 220179, 220180, 220181, 221906],
                "label": [
                    "Heart Rate",
                    "Non Invasive Blood Pressure systolic",
                    "Non Invasive Blood Pressure diastolic",
                    "Non Invasive Blood Pressure mean",
                    "Norepinephrine",
                ],
                "abbreviation": ["HR", "NBPs", "NBPd", "NBPm", "Norepinephrine"],
                "linksto": ["chartevents"] * 4 + ["inputevents"],
                "category": ["Routine Vital Signs"] * 4 + ["Medications"],
                "unitname": ["bpm", "mmHg", "mmHg", "mmHg", "mg"],
                "param_type": ["Numeric"] * 4 + ["Solution"],
                "lownormalvalue": [None] * 5,
                "highnormalvalue": [None] * 5,
            }
        ),
    )
    t = "2150-01-01 02:00:00"
    _write(
        root,
        "icu/chartevents.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90001] * 5,
                "hadm_id": [80010] * 5,
                "stay_id": [70100] * 5,
                "caregiver_id": [1] * 5,
                "charttime": [t, "2150-01-01 03:00:00", t, t, t],
                "storetime": ["2150-01-01 02:10:00", "2150-01-01 02:50:00", t, t, t],
                "itemid": [220045, 220045, 220179, 220180, 220181],
                "value": ["80", "-1", "90", "100", "120"],
                "valuenum": [80, -1, 90, 100, 120],  # HR -1 impossible; S < D; M outside
                "valueuom": ["bpm", "bpm", "mmHg", "mmHg", "mmHg"],
                "warning": [0] * 5,
            }
        ),
    )
    _write(
        root,
        "icu/inputevents.csv.gz",
        pd.DataFrame(
            {
                "subject_id": [90002],
                "hadm_id": [80020],
                "stay_id": [70200],
                "caregiver_id": [1],
                "starttime": ["2150-02-01 09:00:00"],
                "endtime": ["2150-02-01 12:00:00"],
                "storetime": ["2150-02-01 09:05:00"],
                "itemid": [221906],
                "amount": [1.0],
                "amountuom": ["mg"],
                "rate": [0.05],
                "rateuom": ["mcg/kg/min"],
                "statusdescription": ["FinishedRunning"],
                "ordercategoryname": ["Drips"],
            }
        ),
    )
    return root


def test_discover_reports_missing_tables(tmp_path: Path) -> None:
    ds = Dataset(root=make_fixture(tmp_path))
    result = discover(ds)
    assert result["root_exists"]
    assert "icu/chartevents" not in result["missing"]
    assert "hosp/labevents" in result["missing"]  # absent in the fixture: reported, not fatal


def test_checksums_accept_single_space_manifest(tmp_path: Path) -> None:
    root = make_fixture(tmp_path)
    digest = hashlib.sha256((root / "icu/d_items.csv.gz").read_bytes()).hexdigest()
    (root / "SHA256SUMS.txt").write_text(f"{digest} icu/d_items.csv.gz\n{'0' * 64} gone.csv\n")
    result = verify_checksums(Dataset(root=root))
    assert result == {"manifest_present": True, "ok": 1, "mismatched": [], "missing": ["gone.csv"]}


def test_profile_counts_and_missing_table(tmp_path: Path) -> None:
    ds = Dataset(root=make_fixture(tmp_path), chunksize=2)  # force multiple chunks
    prof = profile_table(ds, "icu/chartevents")
    assert prof["rows"] == 5
    assert prof["distinct_ids"] == {"subject_id": 1, "hadm_id": 1, "stay_id": 1}
    assert prof["time_ranges"]["charttime"]["max"].startswith("2150-01-01T03:00")
    assert profile_table(ds, "hosp/labevents") == {"table": "hosp/labevents", "present": False}


def test_missing_columns_are_reported(tmp_path: Path) -> None:
    ds = Dataset(root=make_fixture(tmp_path))
    result = lag_profile(ds, "icu/icustays", "intime", "storetime")
    assert result["missing_columns"] == ["storetime"]


def test_cohort_relationships(tmp_path: Path) -> None:
    summary = cohort_summary(Dataset(root=make_fixture(tmp_path)))
    assert summary["counts"]["patients"] == 2
    assert summary["counts"]["icu_stays"] == 3
    assert summary["multiplicity"]["icu_stays_per_patient"]["2"] == 1
    assert summary["unit_changed_within_stay"] == 1


def test_vitals_mapping_and_checks(tmp_path: Path) -> None:
    report = vital_sign_report(Dataset(root=make_fixture(tmp_path)))
    hr = next(i for i in report["items"] if i["itemid"] == 220045)
    assert hr["observations"] == 2 and hr["label"] == "Heart Rate"
    assert hr["physically_impossible"]["count"] == 1
    assert hr["store_lag_minutes"]["min"] == -10.0  # stored before charttime
    missing_item = next(i for i in report["items"] if i["itemid"] == 220050)
    assert missing_item["in_dictionary"] is False and missing_item["observations"] == 0
    nibp = report["blood_pressure_consistency"]["non_invasive"]
    assert nibp["systolic_below_diastolic"] == 1
    assert nibp["mean_outside_diastolic_systolic"] == 1


def test_vasopressor_feasibility_counts(tmp_path: Path) -> None:
    report = vasopressor_report(Dataset(root=make_fixture(tmp_path)))
    summary = report["vasopressor_summary"]
    assert summary["stays_with_any_vasopressor"] == 1
    # First infusion starts 8 h after ICU admission: a candidate initiation after a 6 h window.
    assert report["baseline_window_exploration"]["6h"]["first_vasopressor_start_after_time"] == 1
    assert report["baseline_window_exploration"]["12h"]["first_vasopressor_start_after_time"] == 0


def test_reports_are_reproducible_and_aggregate_only(tmp_path: Path) -> None:
    root = make_fixture(tmp_path / "data")
    out1, out2 = tmp_path / "r1", tmp_path / "r2"
    run("all", root, out1)
    run("all", root, out2)
    for f in sorted(out1.iterdir()):
        assert f.read_bytes() == (out2 / f.name).read_bytes(), f.name
    # No fixture identifier (subject, admission or stay) may appear in any report.
    text = "".join(f.read_text() for f in out1.iterdir())
    for identifier in ("90001", "90002", "80010", "80020", "70100", "70101", "70200"):
        assert identifier not in text, identifier
    json.loads((out1 / "vitals.json").read_text())


def test_cli_missing_root(tmp_path: Path) -> None:
    assert main(["discover", "--root", str(tmp_path / "nope"), "--out", str(tmp_path)]) == 1
