"""Timestamp semantics: event time vs. storage/availability time (leakage analysis)."""

from typing import Any

import pandas as pd

from app.data_inspection.dataset import Dataset
from app.data_inspection.stats import describe, fraction

# (table, event-time column, availability column)
LAG_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("icu/chartevents", "charttime", "storetime"),
    ("icu/datetimeevents", "charttime", "storetime"),
    ("icu/outputevents", "charttime", "storetime"),
    ("icu/inputevents", "starttime", "storetime"),
    ("icu/procedureevents", "starttime", "storetime"),
    ("hosp/labevents", "charttime", "storetime"),
    ("hosp/microbiologyevents", "charttime", "storetime"),
    ("hosp/emar", "charttime", "storetime"),
)


def lag_profile(ds: Dataset, key: str, event_col: str, avail_col: str) -> dict[str, Any]:
    if not ds.exists(key):
        return {"table": key, "present": False}
    missing = ds.has_columns(key, [event_col, avail_col])
    if missing:
        return {"table": key, "present": True, "missing_columns": missing}

    lags: list[pd.Series] = []
    rows = event_null = avail_null = 0
    for chunk in ds.chunks(key, [event_col, avail_col]):
        ev = pd.to_datetime(chunk[event_col], errors="coerce")
        av = pd.to_datetime(chunk[avail_col], errors="coerce")
        rows += len(chunk)
        event_null += int(ev.isna().sum())
        avail_null += int(av.isna().sum())
        lags.append(((av - ev).dt.total_seconds() / 60).dropna())
    lag = pd.concat(lags) if lags else pd.Series(dtype=float)
    return {
        "table": key,
        "present": True,
        "event_column": event_col,
        "availability_column": avail_col,
        "rows": rows,
        "event_time_missing": event_null,
        "availability_time_missing": avail_null,
        "availability_missing_fraction": fraction(avail_null, rows),
        "lag_minutes": describe(lag, decimals=1),
        "negative_lag_rows": int((lag < 0).sum()),
        "lag_over_60_min_fraction": fraction(int((lag > 60).sum()), len(lag)),
        "lag_over_24_h_fraction": fraction(int((lag > 24 * 60).sum()), len(lag)),
    }


def admission_time_checks(ds: Dataset) -> dict[str, Any]:
    if not ds.exists("hosp/admissions"):
        return {"present": False}
    adm = ds.read(
        "hosp/admissions", ["admittime", "dischtime", "deathtime", "edregtime", "edouttime"]
    )
    for c in adm.columns:
        adm[c] = pd.to_datetime(adm[c], errors="coerce")
    return {
        "present": True,
        "rows": len(adm),
        "discharge_before_admit": int((adm["dischtime"] < adm["admittime"]).sum()),
        "deathtime_present": int(adm["deathtime"].notna().sum()),
        "ed_registration_present": int(adm["edregtime"].notna().sum()),
        "ed_registration_after_admit": int((adm["edregtime"] > adm["admittime"]).sum()),
        "hospital_length_of_stay_hours": describe(
            (adm["dischtime"] - adm["admittime"]).dt.total_seconds() / 3600, decimals=1
        ),
        "admittime_year_range": [
            int(adm["admittime"].dt.year.min()),
            int(adm["admittime"].dt.year.max()),
        ],
    }


def timestamp_report(ds: Dataset) -> dict[str, Any]:
    return {
        "availability_lag": [lag_profile(ds, *pair) for pair in LAG_PAIRS],
        "admissions": admission_time_checks(ds),
        "note": "Dates are de-identified: shifted per patient into the future (years ~2100+). "
        "Intervals within a patient are preserved; calendar dates, weekdays and seasons are not "
        "meaningful, and times cannot be compared across patients.",
    }
