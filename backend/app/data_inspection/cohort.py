"""Patient / admission / ICU-stay relationships and referential integrity."""

from typing import Any

import pandas as pd

from app.data_inspection.dataset import Dataset, MissingTableError
from app.data_inspection.stats import describe, top_counts

COHORT_TABLES = ("hosp/patients", "hosp/admissions", "icu/icustays")


def _per_parent_distribution(child: pd.Series) -> dict[str, int]:
    """How many parents have 1, 2, 3+ children (e.g. stays per patient)."""
    counts = child.value_counts()
    return {
        "1": int((counts == 1).sum()),
        "2": int((counts == 2).sum()),
        "3+": int((counts >= 3).sum()),
        "max": int(counts.max()) if len(counts) else 0,
    }


def cohort_summary(ds: Dataset) -> dict[str, Any]:
    missing = [k for k in COHORT_TABLES if not ds.exists(k)]
    if missing:
        return {"available": False, "missing_tables": missing}
    try:
        patients = ds.read("hosp/patients", ["subject_id", "gender", "anchor_age", "dod"])
        adm = ds.read(
            "hosp/admissions",
            ["subject_id", "hadm_id", "admittime", "dischtime", "deathtime", "admission_type"],
        )
        icu = ds.read(
            "icu/icustays",
            [
                "subject_id",
                "hadm_id",
                "stay_id",
                "first_careunit",
                "last_careunit",
                "intime",
                "outtime",
                "los",
            ],
        )
    except MissingTableError as exc:
        return {"available": False, "error": str(exc)}

    for col in ("admittime", "dischtime", "deathtime"):
        adm[col] = pd.to_datetime(adm[col], errors="coerce")
    for col in ("intime", "outtime"):
        icu[col] = pd.to_datetime(icu[col], errors="coerce")

    los_hours = (icu["outtime"] - icu["intime"]).dt.total_seconds() / 3600
    merged = icu.merge(adm[["hadm_id", "admittime", "dischtime"]], on="hadm_id", how="left")
    within = (merged["intime"] >= merged["admittime"]) & (merged["outtime"] <= merged["dischtime"])
    icu_sorted = icu.sort_values(["subject_id", "intime"])
    readmit_gap_h = (
        icu_sorted.groupby("subject_id")["intime"].diff().dt.total_seconds() / 3600
    ).dropna()

    return {
        "available": True,
        "counts": {
            "patients": int(patients["subject_id"].nunique()),
            "admissions": int(adm["hadm_id"].nunique()),
            "icu_stays": int(icu["stay_id"].nunique()),
            "patients_with_icu_stay": int(icu["subject_id"].nunique()),
            "admissions_with_icu_stay": int(icu["hadm_id"].nunique()),
        },
        "uniqueness": {
            "subject_id_unique_in_patients": bool(patients["subject_id"].is_unique),
            "hadm_id_unique_in_admissions": bool(adm["hadm_id"].is_unique),
            "stay_id_unique_in_icustays": bool(icu["stay_id"].is_unique),
        },
        "referential_integrity": {
            "admissions_subject_not_in_patients": int(
                (~adm["subject_id"].isin(patients["subject_id"])).sum()
            ),
            "icustays_hadm_not_in_admissions": int((~icu["hadm_id"].isin(adm["hadm_id"])).sum()),
            "icustays_subject_mismatch_with_admission": int(
                icu.merge(adm[["hadm_id", "subject_id"]], on="hadm_id", suffixes=("", "_adm"))
                .pipe(lambda d: d["subject_id"] != d["subject_id_adm"])
                .sum()
            ),
            "icu_stays_within_admission_window": int(within.sum()),
            "icu_stays_outside_admission_window": int((~within).sum()),
        },
        "multiplicity": {
            "admissions_per_patient": _per_parent_distribution(adm["subject_id"]),
            "icu_stays_per_patient": _per_parent_distribution(icu["subject_id"]),
            "icu_stays_per_admission": _per_parent_distribution(icu["hadm_id"]),
            "hours_between_consecutive_icu_admissions_same_patient": describe(readmit_gap_h),
        },
        "icu_length_of_stay_hours": describe(los_hours),
        "los_column_days_vs_computed_max_abs_diff_hours": round(
            float(((icu["los"] * 24) - los_hours).abs().max()), 3
        ),
        "icu_stays_shorter_than_6h": int((los_hours < 6).sum()),
        "icu_stays_shorter_than_24h": int((los_hours < 24).sum()),
        "first_careunit": top_counts(icu["first_careunit"]),
        "unit_changed_within_stay": int((icu["first_careunit"] != icu["last_careunit"]).sum()),
        "admission_type": top_counts(adm["admission_type"]),
        "gender": top_counts(patients["gender"]),
        "anchor_age": describe(patients["anchor_age"], decimals=1),
        "in_hospital_deaths_recorded": int(adm["deathtime"].notna().sum()),
        "patients_with_date_of_death": int(patients["dod"].notna().sum()),
    }
