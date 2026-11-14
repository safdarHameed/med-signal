"""chartevents rows -> observation records (verified vital-sign items only).

Per row:
  * only items in VITAL_ITEMS are selected; everything else is "not selected" (not an error)
  * rejected (with reason) if the stay is unknown, the subject does not match the stay,
    charttime is missing/unparsable, valuenum is missing, or the unit is missing
  * kept but counted if the unit differs from the verified unit (normalized = NULL)
  * storetime missing -> recorded_at = charted_at, recorded_at_is_fallback = True
  * charted outside the stay window -> kept, counted (it belongs to the stay in the source)
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pandas as pd

from app.ingestion.config import DATASET_LABEL, SOURCE_DATASET
from app.ingestion.mappings.mimic_iv_demo_v2_2 import VITAL_ITEMS
from app.ingestion.readers.mimic_demo import ROW_NUMBER
from app.ingestion.transformers.timestamps import to_utc_labelled
from app.ingestion.transformers.units import normalize

SOURCE_TABLE = "icu/chartevents"
COLUMNS = [
    "subject_id",
    "stay_id",
    "charttime",
    "storetime",
    "itemid",
    "value",
    "valuenum",
    "valueuom",
]


@dataclass
class ObservationStats:
    source_rows_examined: int = 0
    selected_rows: int = 0
    accepted: int = 0
    rejections: Counter[str] = field(default_factory=Counter)
    by_item: Counter[int] = field(default_factory=Counter)
    by_type: Counter[str] = field(default_factory=Counter)
    by_method: Counter[str] = field(default_factory=Counter)
    by_normalization: Counter[str] = field(default_factory=Counter)
    selected_by_item: Counter[int] = field(default_factory=Counter)
    unit_differs_from_dictionary: int = 0
    recorded_at_fallback: int = 0
    stored_before_charted: int = 0
    effective_availability_differs: int = 0
    outside_stay_window: int = 0
    natural_key_duplicates: int = 0
    _natural_keys: set[tuple[str, int, datetime]] = field(default_factory=set, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_table": SOURCE_TABLE,
            "source_rows_examined": self.source_rows_examined,
            "selected_rows": self.selected_rows,
            "selected_by_item": {str(k): v for k, v in sorted(self.selected_by_item.items())},
            "accepted": self.accepted,
            "rejected": sum(self.rejections.values()),
            "rejections": dict(sorted(self.rejections.items())),
            "by_type": dict(sorted(self.by_type.items())),
            "by_item": {str(k): v for k, v in sorted(self.by_item.items())},
            "by_method": dict(sorted(self.by_method.items())),
            "by_normalization_rule": dict(sorted(self.by_normalization.items())),
            "unit_differs_from_dictionary": self.unit_differs_from_dictionary,
            "missing_storetime_fallback_to_charttime": self.recorded_at_fallback,
            "storetime_before_charttime": self.stored_before_charted,
            "charted_outside_stay_window": self.outside_stay_window,
            "natural_key_duplicates_stay_item_charttime": self.natural_key_duplicates,
        }


def transform_observation_chunk(
    chunk: pd.DataFrame,
    stay_subject: dict[str, str],
    stay_window: dict[str, tuple[pd.Timestamp, pd.Timestamp]],
    stats: ObservationStats,
) -> list[dict[str, Any]]:
    stats.source_rows_examined += len(chunk)
    rows = chunk[chunk["itemid"].isin(VITAL_ITEMS.keys())].copy()
    stats.selected_rows += len(rows)
    if rows.empty:
        return []
    rows["charted"] = to_utc_labelled(rows["charttime"])
    rows["stored"] = to_utc_labelled(rows["storetime"])

    records: list[dict[str, Any]] = []
    for r in rows.itertuples(index=False):
        itemid = int(r.itemid)
        stats.selected_by_item[itemid] += 1
        stay_id = None if pd.isna(r.stay_id) else str(int(r.stay_id))
        reason = None
        if stay_id is None or stay_id not in stay_subject:
            reason = "unknown_stay"
        elif pd.isna(r.subject_id) or str(int(r.subject_id)) != stay_subject[stay_id]:
            reason = "subject_stay_mismatch"
        elif pd.isna(r.charted):
            reason = "missing_or_invalid_charttime"
        elif pd.isna(r.valuenum):
            reason = "missing_numeric_value"
        elif pd.isna(r.valueuom) or not str(r.valueuom).strip():
            reason = "missing_unit"
        if reason:
            stats.rejections[reason] += 1
            continue

        assert stay_id is not None  # guaranteed by the unknown_stay check above
        item = VITAL_ITEMS[itemid]
        unit = str(r.valueuom)
        value = float(r.valuenum)
        norm = normalize(value, unit, item.expected_unit)
        if unit != item.expected_unit:
            stats.unit_differs_from_dictionary += 1
        charted = r.charted.to_pydatetime()
        fallback = pd.isna(r.stored)
        recorded = charted if fallback else r.stored.to_pydatetime()
        if fallback:
            stats.recorded_at_fallback += 1
        elif recorded < charted:
            stats.stored_before_charted += 1
        # Derived only for reporting; mirrors Observation.available_at_expression().
        if max(charted, recorded) != recorded:
            stats.effective_availability_differs += 1
        start, end = stay_window[stay_id]
        if charted < start or (pd.notna(end) and charted > end):
            stats.outside_stay_window += 1
        key = (stay_id, itemid, charted)
        if key in stats._natural_keys:
            stats.natural_key_duplicates += 1
        stats._natural_keys.add(key)

        stats.accepted += 1
        stats.by_item[itemid] += 1
        stats.by_type[item.observation_type.value] += 1
        stats.by_method[item.method.value] += 1
        stats.by_normalization[norm.rule or "none"] += 1
        records.append(
            {
                "source_stay_identifier": stay_id,  # resolved to UUIDs at load time
                "observation_type": item.observation_type,
                "numeric_value": value,
                "unit": unit,
                "charted_at": charted,
                "recorded_at": recorded,
                "recorded_at_is_fallback": fallback,
                "source": f"{DATASET_LABEL}:chartevents",
                # Non-identifying reference (item only). Row identity lives below.
                "source_reference": f"itemid:{itemid}",
                "source_dataset": SOURCE_DATASET,
                "source_table": SOURCE_TABLE,
                "source_row_identifier": str(int(getattr(r, ROW_NUMBER))),
                "source_item_identifier": str(itemid),
                "measurement_method": item.method,
                "original_value": None if pd.isna(r.value) else str(r.value)[:64],
                "original_unit": unit,
                "normalized_value": norm.value,
                "normalized_unit": norm.unit,
                "normalization_rule": norm.rule,
            }
        )
    return records
