"""Patients and ICU stays: source rows -> MedSignal records with pseudonyms.

Pseudonyms are assigned deterministically: patients ranked by numeric ``subject_id``
(MIMIC-DEMO-001 ...), stays numbered per patient by ``intime`` (MIMIC-DEMO-001-S1 ...).
Raw identifiers are kept only in backend provenance columns.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from app.ingestion.config import (
    DISPLAY_IDENTIFIER_FORMAT,
    PATIENT_IDENTIFIER_FORMAT,
    SOURCE_DATASET,
    STAY_IDENTIFIER_FORMAT,
)
from app.ingestion.transformers.timestamps import to_utc_labelled


@dataclass
class CohortResult:
    patients: list[dict[str, Any]] = field(default_factory=list)
    stays: list[dict[str, Any]] = field(default_factory=list)
    # source stay_id -> source subject_id, for accepted stays only
    stay_subject: dict[str, str] = field(default_factory=dict)
    stay_window: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = field(default_factory=dict)
    patient_rejections: Counter[str] = field(default_factory=Counter)
    stay_rejections: Counter[str] = field(default_factory=Counter)
    source_patient_rows: int = 0
    source_stay_rows: int = 0


def _id(value: Any) -> str:
    return str(int(value))


def transform_cohort(
    patients: pd.DataFrame, admissions: pd.DataFrame, icustays: pd.DataFrame
) -> CohortResult:
    result = CohortResult(source_patient_rows=len(patients), source_stay_rows=len(icustays))

    pts = patients.dropna(subset=["subject_id"])
    result.patient_rejections["missing_subject_id"] += len(patients) - len(pts)
    duplicated = pts["subject_id"].duplicated(keep="first")
    result.patient_rejections["duplicate_subject_id"] += int(duplicated.sum())
    pts = pts[~duplicated].sort_values("subject_id")
    width = max(3, len(str(len(pts))))

    display_by_subject: dict[str, str] = {}
    for rank, subject in enumerate(pts["subject_id"], start=1):
        sid = _id(subject)
        display = DISPLAY_IDENTIFIER_FORMAT.format(rank=rank, width=width)
        display_by_subject[sid] = display
        result.patients.append(
            {
                "source_dataset": SOURCE_DATASET,
                "source_patient_identifier": sid,
                "patient_identifier": PATIENT_IDENTIFIER_FORMAT.format(rank=rank, width=width),
                "display_identifier": display,
            }
        )

    adm_subject = {
        _id(h): _id(s) for h, s in zip(admissions["hadm_id"], admissions["subject_id"], strict=True)
    }
    stays = icustays.copy()
    stays["intime_utc"] = to_utc_labelled(stays["intime"])
    stays["outtime_utc"] = to_utc_labelled(stays["outtime"])
    stays = stays.sort_values(["subject_id", "intime_utc", "stay_id"])

    per_patient: Counter[str] = Counter()
    seen: set[str] = set()
    for row in stays.itertuples(index=False):
        stay_id, subject, hadm = _id(row.stay_id), _id(row.subject_id), _id(row.hadm_id)
        reason = None
        if stay_id in seen:
            reason = "duplicate_stay_id"
        elif subject not in display_by_subject:
            reason = "unknown_patient"
        elif hadm not in adm_subject:
            reason = "unknown_admission"
        elif adm_subject[hadm] != subject:
            reason = "admission_patient_mismatch"
        elif pd.isna(row.intime_utc):
            reason = "missing_intime"
        elif pd.isna(row.first_careunit):
            reason = "missing_care_unit"
        elif pd.notna(row.outtime_utc) and row.outtime_utc < row.intime_utc:
            reason = "outtime_before_intime"
        if reason:
            result.stay_rejections[reason] += 1
            continue
        seen.add(stay_id)
        per_patient[subject] += 1
        result.stay_subject[stay_id] = subject
        result.stay_window[stay_id] = (row.intime_utc, row.outtime_utc)
        result.stays.append(
            {
                "source_dataset": SOURCE_DATASET,
                "source_stay_identifier": stay_id,
                "source_admission_identifier": hadm,
                "source_patient_identifier": subject,  # resolved to patient_id at load time
                "admission_identifier": STAY_IDENTIFIER_FORMAT.format(
                    display=display_by_subject[subject], index=per_patient[subject]
                ),
                "unit_name": str(row.first_careunit),
                "admission_time": row.intime_utc.to_pydatetime(),
                "discharge_time": None
                if pd.isna(row.outtime_utc)
                else row.outtime_utc.to_pydatetime(),
            }
        )
    return result
