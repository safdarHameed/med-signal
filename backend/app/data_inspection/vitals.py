"""Vital-sign item mapping, coverage and data-quality characteristics (chartevents).

The candidate list below was derived by searching ``icu/d_items`` labels and is
*verified* at run time: every item ID is checked against the downloaded dictionary
and its observed usage in ``chartevents``. Roles:

  primary      - the routinely charted item for this vital sign
  alternative  - a different measurement method/source for the same concept
                 (e.g. invasive vs. non-invasive BP); kept separate, never merged silently
  excluded     - label matches but the item is not a patient measurement
                 (alarm limits, device settings, device pressures, text items)

No clinical thresholds are applied anywhere in this module. The only value checks
are physical/logical consistency checks (e.g. a negative heart rate, SpO2 > 100 %,
systolic < diastolic at the same time) and unit-mixing detection.
"""

import re
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.data_inspection.dataset import Dataset, MissingTableError
from app.data_inspection.stats import describe, fraction, top_counts

VITALS = (
    "heart_rate",
    "respiratory_rate",
    "oxygen_saturation",
    "systolic_bp",
    "diastolic_bp",
    "mean_arterial_pressure",
    "temperature",
)


@dataclass(frozen=True)
class Candidate:
    vital: str
    itemid: int
    role: str  # primary | alternative | excluded
    method: str
    note: str = ""


C = Candidate
CANDIDATES: tuple[Candidate, ...] = (
    C("heart_rate", 220045, "primary", "monitor"),
    C("heart_rate", 220046, "excluded", "alarm", "Alarm limit setting"),
    C("heart_rate", 220047, "excluded", "alarm", "Alarm limit setting"),
    C("respiratory_rate", 220210, "primary", "monitor/charted"),
    C("respiratory_rate", 224690, "alternative", "ventilator", "Total RR from ventilator"),
    C("respiratory_rate", 224689, "alternative", "ventilator", "Spontaneous RR from ventilator"),
    C("respiratory_rate", 224688, "excluded", "setting", "Ventilator set rate, not a measurement"),
    C("oxygen_saturation", 220277, "primary", "pulse oximetry"),
    C(
        "oxygen_saturation",
        220227,
        "alternative",
        "arterial blood gas",
        "SaO2 (lab-derived; different measurement than SpO2)",
    ),
    C("oxygen_saturation", 223769, "excluded", "alarm", "Alarm limit setting"),
    C("oxygen_saturation", 223770, "excluded", "alarm", "Alarm limit setting"),
    C("systolic_bp", 220179, "primary", "non-invasive"),
    C("systolic_bp", 220050, "primary", "arterial line"),
    C("systolic_bp", 225309, "alternative", "arterial line", "Secondary ART BP item"),
    C("systolic_bp", 224167, "alternative", "manual cuff", "Manual, left"),
    C("systolic_bp", 227243, "alternative", "manual cuff", "Manual, right"),
    C("diastolic_bp", 220180, "primary", "non-invasive"),
    C("diastolic_bp", 220051, "primary", "arterial line"),
    C("diastolic_bp", 225310, "alternative", "arterial line", "Secondary ART BP item"),
    C("diastolic_bp", 224643, "alternative", "manual cuff", "Manual, left"),
    C("diastolic_bp", 227242, "alternative", "manual cuff", "Manual, right"),
    C("mean_arterial_pressure", 220181, "primary", "non-invasive"),
    C("mean_arterial_pressure", 220052, "primary", "arterial line"),
    C("mean_arterial_pressure", 225312, "alternative", "arterial line", "Secondary ART BP item"),
    C("mean_arterial_pressure", 224322, "excluded", "device", "IABP-assisted mean"),
    C("temperature", 223761, "primary", "charted", "Fahrenheit"),
    C("temperature", 223762, "primary", "charted", "Celsius"),
    C("temperature", 226329, "alternative", "blood (CCO catheter)", "Celsius"),
    C("temperature", 224027, "excluded", "assessment", "Skin temperature, text"),
    C("temperature", 227054, "excluded", "score", "APACHE IV score input"),
)

DICTIONARY_PATTERN = re.compile(
    r"heart rate|respiratory rate|spo2|o2 saturation|blood pressure|systolic|diastolic|"
    r"\bmean\b|temperature",
    re.IGNORECASE,
)

# Physical/logical impossibilities only (not clinical thresholds).
IMPOSSIBLE_RULES: dict[str, str] = {
    "heart_rate": "value <= 0",
    "respiratory_rate": "value < 0",
    "oxygen_saturation": "value <= 0 or value > 100",
    "systolic_bp": "value <= 0",
    "diastolic_bp": "value < 0",
    "mean_arterial_pressure": "value <= 0",
    "temperature": "value <= 0",
}


def search_dictionary(ds: Dataset) -> list[dict[str, Any]]:
    """All chartevents dictionary entries whose label matches vital-sign terms."""
    d = ds.read("icu/d_items")
    hits = d[(d["linksto"] == "chartevents") & d["label"].str.contains(DICTIONARY_PATTERN)]
    cols = ["itemid", "label", "abbreviation", "category", "unitname", "param_type"]
    return [
        {k: (None if pd.isna(v) else (int(v) if k == "itemid" else str(v))) for k, v in row.items()}
        for row in hits[cols].sort_values("itemid").to_dict("records")
    ]


def _load_vital_rows(ds: Dataset, itemids: set[int]) -> pd.DataFrame:
    usecols = [
        "stay_id",
        "itemid",
        "charttime",
        "storetime",
        "value",
        "valuenum",
        "valueuom",
        "warning",
    ]
    frames = [
        chunk[chunk["itemid"].isin(itemids)]
        for chunk in ds.chunks("icu/chartevents", usecols, dtype={"value": "string"})
    ]
    rows = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=usecols)
    rows["charttime"] = pd.to_datetime(rows["charttime"], errors="coerce")
    rows["storetime"] = pd.to_datetime(rows.get("storetime"), errors="coerce")
    return rows


def _intervals_minutes(rows: pd.DataFrame) -> pd.Series:
    ordered = rows.sort_values(["stay_id", "charttime"])
    return (ordered.groupby("stay_id")["charttime"].diff().dt.total_seconds() / 60).dropna()


def _pair_consistency(rows: pd.DataFrame, sys_id: int, dia_id: int, map_id: int) -> dict[str, Any]:
    """Logical consistency of simultaneous S/D/M values from the same method."""
    keyed = rows[rows["itemid"].isin([sys_id, dia_id, map_id])].dropna(subset=["valuenum"])
    wide = keyed.pivot_table(
        index=["stay_id", "charttime"], columns="itemid", values="valuenum", aggfunc="first"
    )
    if sys_id not in wide or dia_id not in wide:
        return {"paired_sets": 0}
    both = wide.dropna(subset=[sys_id, dia_id])
    out: dict[str, Any] = {
        "paired_sets": len(both),
        "systolic_below_diastolic": int((both[sys_id] < both[dia_id]).sum()),
        "systolic_equal_diastolic": int((both[sys_id] == both[dia_id]).sum()),
    }
    if map_id in wide:
        full = both.dropna(subset=[map_id])
        out["sets_with_mean"] = len(full)
        out["mean_outside_diastolic_systolic"] = int(
            ((full[map_id] < full[dia_id]) | (full[map_id] > full[sys_id])).sum()
        )
    return out


def vital_sign_report(ds: Dataset) -> dict[str, Any]:
    try:
        dictionary = ds.read("icu/d_items")
        icustays = ds.read("icu/icustays", ["stay_id", "intime", "outtime"])
    except MissingTableError as exc:
        return {"available": False, "error": f"missing table: {exc}"}
    if not ds.exists("icu/chartevents"):
        return {"available": False, "error": "missing table: icu/chartevents"}

    icustays["intime"] = pd.to_datetime(icustays["intime"])
    icustays["outtime"] = pd.to_datetime(icustays["outtime"])
    n_stays = int(icustays["stay_id"].nunique())
    dict_by_id = dictionary.set_index("itemid")

    itemids = {c.itemid for c in CANDIDATES}
    rows = _load_vital_rows(ds, itemids)
    rows = rows.merge(icustays, on="stay_id", how="left")
    rows["store_lag_min"] = (rows["storetime"] - rows["charttime"]).dt.total_seconds() / 60
    outside = (rows["charttime"] < rows["intime"]) | (rows["charttime"] > rows["outtime"])

    items: list[dict[str, Any]] = []
    for cand in CANDIDATES:
        sub = rows[rows["itemid"] == cand.itemid]
        meta = dict_by_id.loc[cand.itemid] if cand.itemid in dict_by_id.index else None
        numeric = sub["valuenum"].dropna()
        entry: dict[str, Any] = {
            "vital": cand.vital,
            "itemid": cand.itemid,
            "role": cand.role,
            "method": cand.method,
            "note": cand.note,
            "in_dictionary": meta is not None,
            "label": None if meta is None else str(meta["label"]),
            "category": None if meta is None else str(meta["category"]),
            "dictionary_unit": None
            if meta is None or pd.isna(meta["unitname"])
            else str(meta["unitname"]),
            "observations": len(sub),
            "distinct_stays": int(sub["stay_id"].nunique()),
            "stay_coverage": fraction(int(sub["stay_id"].nunique()), n_stays),
            "valuenum_missing": int(sub["valuenum"].isna().sum()),
            "observed_units": top_counts(sub["valueuom"], 5) if len(sub) else {},
            "warning_flagged": int((sub["warning"] == 1).sum()) if "warning" in sub else None,
            "values": describe(numeric),
            "store_lag_minutes": describe(sub["store_lag_min"], decimals=1),
            "outside_stay_window": int(outside[sub.index].sum()),
        }
        if cand.role != "excluded" and len(sub):
            rule = IMPOSSIBLE_RULES[cand.vital]
            entry["physically_impossible"] = {
                "rule": rule,
                "count": int(pd.DataFrame({"value": numeric}).query(rule).shape[0]),
            }
            dup_key = sub[["stay_id", "charttime"]]
            entry["duplicate_timestamps"] = int(dup_key.duplicated().sum())
            entry["same_time_conflicting_values"] = int(
                sub.dropna(subset=["valuenum"])
                .groupby(["stay_id", "charttime"])["valuenum"]
                .nunique()
                .gt(1)
                .sum()
            )
        items.append(entry)

    # Coverage uses primary items only; temperature counts both units (never converted).
    coverage = {}
    for vital in VITALS:
        primary_ids = [c.itemid for c in CANDIDATES if c.vital == vital and c.role == "primary"]
        sub = rows[rows["itemid"].isin(primary_ids) & rows["valuenum"].notna()]
        per_stay = sub.groupby("stay_id").agg(
            n=("charttime", "size"),
            first=("charttime", "min"),
            intime=("intime", "first"),
            outtime=("outtime", "first"),
        )
        hours = (per_stay["outtime"] - per_stay["intime"]).dt.total_seconds() / 3600
        intervals = _intervals_minutes(sub.drop_duplicates(["stay_id", "charttime"]))
        coverage[vital] = {
            "primary_itemids": primary_ids,
            "stays_with_any": len(per_stay),
            "stays_total": n_stays,
            "stay_coverage": fraction(len(per_stay), n_stays),
            "observations": len(sub),
            "observations_per_stay": describe(per_stay["n"], decimals=1),
            "observations_per_stay_hour": describe(
                per_stay["n"] / hours.where(hours > 0), decimals=2
            ),
            "minutes_between_observations": describe(intervals, decimals=1),
            "gaps_over_60_min_fraction": fraction(int((intervals > 60).sum()), len(intervals)),
            "gaps_over_240_min_fraction": fraction(int((intervals > 240).sum()), len(intervals)),
            "hours_from_icu_admission_to_first": describe(
                (per_stay["first"] - per_stay["intime"]).dt.total_seconds() / 3600, decimals=2
            ),
        }

    temp_f = rows[rows["itemid"] == 223761]["valuenum"].dropna()
    temp_c = rows[rows["itemid"] == 223762]["valuenum"].dropna()
    unit_mixing = {
        "fahrenheit_item_values_below_50": int((temp_f < 50).sum()),
        "celsius_item_values_above_50": int((temp_c > 50).sum()),
        "note": "Values in the wrong numeric range for their item's unit suggest unit entry "
        "errors; they are counted, not corrected.",
    }

    consistency = {
        "non_invasive": _pair_consistency(rows, 220179, 220180, 220181),
        "arterial_line": _pair_consistency(rows, 220050, 220051, 220052),
    }

    return {
        "available": True,
        "icu_stays": n_stays,
        "dictionary_matches": search_dictionary(ds),
        "items": items,
        "coverage": coverage,
        "temperature_unit_mixing": unit_mixing,
        "blood_pressure_consistency": consistency,
        "observations_outside_stay_window_total": int(outside.sum()),
        "chartevents_rows_for_candidate_items": len(rows),
    }
