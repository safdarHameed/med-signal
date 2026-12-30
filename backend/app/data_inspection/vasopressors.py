"""Feasibility inspection for a *candidate* outcome: new vasopressor initiation.

This module only counts what is identifiable in the data. It does not define the
outcome, and vasopressor initiation is treated as a treatment event, not as a
diagnosis of deterioration.
"""

import re
from typing import Any

import pandas as pd

from app.data_inspection.dataset import Dataset, MissingTableError
from app.data_inspection.stats import describe, fraction, top_counts

VASOPRESSOR_PATTERN = re.compile(
    r"norepinephrine|epinephrine|vasopressin|phenylephrine|dopamine|angiotensin", re.IGNORECASE
)
INOTROPE_PATTERN = re.compile(r"dobutamine|milrinone|isuprel|isoproterenol", re.IGNORECASE)
HOSP_MEDICATION_PATTERN = (
    r"norepinephrine|levophed|epinephrine|vasopressin|phenylephrine|neosynephrine|dopamine|"
    r"angiotensin|giapreza"
)
# Hours after ICU admission used to describe a vasopressor-free baseline window (exploratory).
BASELINE_WINDOWS_H = (1, 6, 12, 24)


def _dictionary_items(ds: Dataset) -> pd.DataFrame:
    d = ds.read("icu/d_items")
    meds = d[d["linksto"] == "inputevents"].copy()
    meds["class"] = None
    meds.loc[meds["label"].str.contains(VASOPRESSOR_PATTERN), "class"] = "vasopressor"
    meds.loc[meds["label"].str.contains(INOTROPE_PATTERN), "class"] = "inotrope"
    return meds[meds["class"].notna()]


def _episodes(events: pd.DataFrame, gap_hours: float = 1.0) -> pd.DataFrame:
    """Merge infusion rows into continuous exposure episodes per stay (any vasopressor)."""
    ev = events.sort_values(["stay_id", "starttime"])
    episodes = []
    for stay_id, grp in ev.groupby("stay_id"):
        cur_start: Any = None
        cur_end: Any = None
        for start, end in zip(grp["starttime"], grp["endtime"], strict=True):
            if cur_start is None:
                cur_start, cur_end = start, end
            elif start <= cur_end + pd.Timedelta(hours=gap_hours):
                cur_end = max(cur_end, end)
            else:
                episodes.append((stay_id, cur_start, cur_end))
                cur_start, cur_end = start, end
        if cur_start is not None:
            episodes.append((stay_id, cur_start, cur_end))
    return pd.DataFrame(episodes, columns=["stay_id", "start", "end"])


def _hosp_mentions(ds: Dataset, key: str, column: str) -> dict[str, Any]:
    if not ds.exists(key):
        return {"present": False}
    if ds.has_columns(key, [column]):
        return {"present": True, "error": f"column {column} missing"}
    rows, hadm = 0, set()
    for chunk in ds.chunks(key, [column, "hadm_id"]):
        hit = chunk[
            chunk[column]
            .astype(str)
            .str.contains(HOSP_MEDICATION_PATTERN, case=False, regex=True, na=False)
        ]
        rows += len(hit)
        hadm.update(hit["hadm_id"].dropna().unique().tolist())
    return {"present": True, "matching_rows": rows, "distinct_admissions": len(hadm)}


def vasopressor_report(ds: Dataset) -> dict[str, Any]:
    try:
        items = _dictionary_items(ds)
        icu = ds.read("icu/icustays", ["stay_id", "subject_id", "intime", "outtime"])
    except MissingTableError as exc:
        return {"available": False, "error": f"missing table: {exc}"}
    if not ds.exists("icu/inputevents"):
        return {"available": False, "error": "missing table: icu/inputevents"}

    icu["intime"] = pd.to_datetime(icu["intime"])
    icu["outtime"] = pd.to_datetime(icu["outtime"])
    ids = set(items["itemid"].astype(int))
    cols = [
        "stay_id",
        "itemid",
        "starttime",
        "endtime",
        "storetime",
        "amount",
        "amountuom",
        "rate",
        "rateuom",
        "statusdescription",
        "ordercategoryname",
    ]
    frames = [c[c["itemid"].isin(ids)] for c in ds.chunks("icu/inputevents", cols)]
    events = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)
    for col in ("starttime", "endtime", "storetime"):
        events[col] = pd.to_datetime(events[col], errors="coerce")
    events = events.merge(icu, on="stay_id", how="left")
    events["class"] = events["itemid"].map(dict(zip(items["itemid"], items["class"], strict=True)))

    per_item = []
    for _, item in items.sort_values(["class", "itemid"]).iterrows():
        sub = events[events["itemid"] == item["itemid"]]
        per_item.append(
            {
                "itemid": int(item["itemid"]),
                "label": str(item["label"]),
                "class": item["class"],
                "dictionary_unit": None if pd.isna(item["unitname"]) else str(item["unitname"]),
                "events": len(sub),
                "distinct_stays": int(sub["stay_id"].nunique()),
                "distinct_patients": int(sub["subject_id"].nunique()),
                "rate_units": top_counts(sub["rateuom"], 5) if len(sub) else {},
                "status": top_counts(sub["statusdescription"], 5) if len(sub) else {},
            }
        )

    vaso = events[events["class"] == "vasopressor"].dropna(subset=["starttime", "endtime"])
    episodes = _episodes(vaso).merge(icu[["stay_id", "intime"]], on="stay_id")
    episodes["hours_from_icu_admission"] = (
        episodes["start"] - episodes["intime"]
    ).dt.total_seconds() / 3600
    first = episodes.sort_values("start").groupby("stay_id").first()
    los_h = ((icu["outtime"] - icu["intime"]).dt.total_seconds() / 3600).set_axis(icu["stay_id"])

    baseline = {}
    for h in BASELINE_WINDOWS_H:
        # Stays still in the ICU at h hours with no vasopressor exposure before h ...
        at_risk = los_h[los_h > h].index
        exposed_before = set(first[first["hours_from_icu_admission"] < h].index)
        free = [s for s in at_risk if s not in exposed_before]
        # ... and of those, how many have a first vasopressor start after h.
        initiations = first[first.index.isin(free) & (first["hours_from_icu_admission"] >= h)]
        baseline[f"{h}h"] = {
            "stays_in_icu_at_time": len(at_risk),
            "vasopressor_free_at_time": len(free),
            "first_vasopressor_start_after_time": len(initiations),
        }

    return {
        "available": True,
        "dictionary_items": per_item,
        "vasopressor_summary": {
            "infusion_rows": len(vaso),
            "stays_with_any_vasopressor": int(vaso["stay_id"].nunique()),
            "patients_with_any_vasopressor": int(vaso["subject_id"].nunique()),
            "stays_total": int(icu["stay_id"].nunique()),
            "stay_fraction": fraction(
                int(vaso["stay_id"].nunique()), int(icu["stay_id"].nunique())
            ),
            "exposure_episodes_gap_merged_1h": len(episodes),
            "episodes_per_exposed_stay": describe(episodes.groupby("stay_id").size(), decimals=1),
            "first_episode_hours_from_icu_admission": describe(
                first["hours_from_icu_admission"], decimals=1
            ),
            "first_episode_started_before_icu_admission": int(
                (first["hours_from_icu_admission"] < 0).sum()
            ),
            "store_lag_minutes": describe(
                (vaso["storetime"] - vaso["starttime"]).dt.total_seconds() / 60, decimals=1
            ),
            "starttime_after_endtime_rows": int((vaso["starttime"] > vaso["endtime"]).sum()),
        },
        "baseline_window_exploration": baseline,
        "hospital_medication_sources": {
            "hosp/pharmacy.medication": _hosp_mentions(ds, "hosp/pharmacy", "medication"),
            "hosp/prescriptions.drug": _hosp_mentions(ds, "hosp/prescriptions", "drug"),
            "hosp/emar.medication": _hosp_mentions(ds, "hosp/emar", "medication"),
        },
    }
