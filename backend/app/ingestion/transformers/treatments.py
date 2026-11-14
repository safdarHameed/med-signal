"""inputevents rows -> treatment-event records (verified vasopressor items only).

Each source row is one rate *segment* of an order (statuses such as ChangeDose/Rate,
Paused, Stopped, FinishedRunning). Rows are stored individually with their status,
administration category and order links; no courses, initiations or outcomes are derived.
"""

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from app.ingestion.config import SOURCE_DATASET
from app.ingestion.mappings.mimic_iv_demo_v2_2 import VASOPRESSOR_ITEMS
from app.ingestion.readers.mimic_demo import ROW_NUMBER
from app.ingestion.transformers.timestamps import to_utc_labelled

SOURCE_TABLE = "icu/inputevents"
COLUMNS = [
    "subject_id",
    "stay_id",
    "starttime",
    "endtime",
    "storetime",
    "itemid",
    "amount",
    "amountuom",
    "rate",
    "rateuom",
    "orderid",
    "linkorderid",
    "statusdescription",
    "ordercategorydescription",
]


@dataclass
class TreatmentStats:
    source_rows_examined: int = 0
    selected_rows: int = 0
    accepted: int = 0
    rejections: Counter[str] = field(default_factory=Counter)
    by_medication: Counter[str] = field(default_factory=Counter)
    by_item: Counter[int] = field(default_factory=Counter)
    by_status: Counter[str] = field(default_factory=Counter)
    by_administration_category: Counter[str] = field(default_factory=Counter)
    by_rate_unit: Counter[str] = field(default_factory=Counter)
    missing_rate: int = 0
    unexpected_rate_unit: int = 0
    missing_storetime: int = 0
    recorded_before_start: int = 0
    effective_availability_differs: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_table": SOURCE_TABLE,
            "source_rows_examined": self.source_rows_examined,
            "selected_rows": self.selected_rows,
            "accepted": self.accepted,
            "rejected": sum(self.rejections.values()),
            "rejections": dict(sorted(self.rejections.items())),
            "by_medication": dict(sorted(self.by_medication.items())),
            "by_item": {str(k): v for k, v in sorted(self.by_item.items())},
            "by_status": dict(sorted(self.by_status.items())),
            "by_administration_category": dict(sorted(self.by_administration_category.items())),
            "by_rate_unit": dict(sorted(self.by_rate_unit.items())),
            "missing_rate": self.missing_rate,
            "unexpected_rate_unit": self.unexpected_rate_unit,
            "missing_storetime": self.missing_storetime,
        }


def _opt_str(value: Any) -> str | None:
    if pd.isna(value):
        return None
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _opt_float(value: Any) -> float | None:
    return None if pd.isna(value) else float(value)


def transform_treatment_chunk(
    chunk: pd.DataFrame, stay_subject: dict[str, str], stats: TreatmentStats
) -> list[dict[str, Any]]:
    stats.source_rows_examined += len(chunk)
    rows = chunk[chunk["itemid"].isin(VASOPRESSOR_ITEMS.keys())].copy()
    stats.selected_rows += len(rows)
    if rows.empty:
        return []
    rows["start"] = to_utc_labelled(rows["starttime"])
    rows["end"] = to_utc_labelled(rows["endtime"])
    rows["stored"] = to_utc_labelled(rows["storetime"])

    records: list[dict[str, Any]] = []
    for r in rows.itertuples(index=False):
        stay_id = None if pd.isna(r.stay_id) else str(int(r.stay_id))
        reason = None
        if stay_id is None or stay_id not in stay_subject:
            reason = "unknown_stay"
        elif pd.isna(r.subject_id) or str(int(r.subject_id)) != stay_subject[stay_id]:
            reason = "subject_stay_mismatch"
        elif pd.isna(r.start):
            reason = "missing_or_invalid_starttime"
        elif pd.notna(r.end) and r.end < r.start:
            reason = "endtime_before_starttime"
        if reason:
            stats.rejections[reason] += 1
            continue

        med = VASOPRESSOR_ITEMS[int(r.itemid)]
        rate_unit = None if pd.isna(r.rateuom) else str(r.rateuom)
        if pd.isna(r.rate):
            stats.missing_rate += 1
        if rate_unit is not None and rate_unit not in med.expected_rate_units:
            stats.unexpected_rate_unit += 1
        if pd.isna(r.stored):
            stats.missing_storetime += 1
        else:
            if r.stored < r.start:
                stats.recorded_before_start += 1
            # Derived only for reporting; mirrors TreatmentEvent.available_at_expression().
            if max(r.start, r.stored) != r.stored:
                stats.effective_availability_differs += 1
        stats.accepted += 1
        stats.by_medication[med.medication_name] += 1
        stats.by_item[med.itemid] += 1
        stats.by_status[str(r.statusdescription)] += 1
        stats.by_administration_category[str(r.ordercategorydescription)] += 1
        stats.by_rate_unit[str(rate_unit)] += 1
        records.append(
            {
                "source_stay_identifier": stay_id,
                "source_dataset": SOURCE_DATASET,
                "source_table": SOURCE_TABLE,
                "source_row_identifier": str(int(getattr(r, ROW_NUMBER))),
                "source_item_identifier": str(med.itemid),
                "source_order_identifier": _opt_str(r.orderid),
                "source_link_order_identifier": _opt_str(r.linkorderid),
                "medication_name": med.medication_name,
                "administration_category": _opt_str(r.ordercategorydescription),
                "status": _opt_str(r.statusdescription),
                "start_time": r.start.to_pydatetime(),
                "end_time": None if pd.isna(r.end) else r.end.to_pydatetime(),
                "recorded_at": None if pd.isna(r.stored) else r.stored.to_pydatetime(),
                "original_rate": _opt_float(r.rate),
                "original_unit": rate_unit,
                "original_amount": _opt_float(r.amount),
                "original_amount_unit": _opt_str(r.amountuom),
            }
        )
    return records
