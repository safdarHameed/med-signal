"""Per-table profiling: rows, columns, inferred types, missingness, IDs, time ranges."""

from typing import Any

import pandas as pd

from app.data_inspection.dataset import (
    EXPECTED_TABLES,
    ID_COLUMNS,
    TABLES_BY_KEY,
    Dataset,
    MissingTableError,
)
from app.data_inspection.stats import fraction


def profile_table(ds: Dataset, key: str) -> dict[str, Any]:
    spec = TABLES_BY_KEY[key]
    try:
        columns = ds.header(key)
    except MissingTableError:
        return {"table": key, "present": False}

    rows = 0
    nulls = dict.fromkeys(columns, 0)
    dtypes: dict[str, str] = {}
    ids: dict[str, set[Any]] = {c: set() for c in ID_COLUMNS if c in columns}
    times = [c for c in spec.time_columns if c in columns]
    tmin: dict[str, pd.Timestamp] = {}
    tmax: dict[str, pd.Timestamp] = {}
    unparsable = dict.fromkeys(times, 0)

    for chunk in ds.chunks(key):
        rows += len(chunk)
        for col, n in chunk.isna().sum().items():
            nulls[str(col)] += int(n)
        if not dtypes:  # inferred from the first chunk
            dtypes = {str(c): str(t) for c, t in chunk.dtypes.items()}
        for col, seen in ids.items():
            seen.update(chunk[col].dropna().unique().tolist())
        for col in times:
            raw = chunk[col]
            parsed = pd.to_datetime(raw, errors="coerce")
            unparsable[col] += int((raw.notna() & parsed.isna()).sum())
            if parsed.notna().any():
                lo, hi = parsed.min(), parsed.max()
                tmin[col] = min(tmin.get(col, lo), lo)
                tmax[col] = max(tmax.get(col, hi), hi)

    return {
        "table": key,
        "present": True,
        "rows": rows,
        "columns": [
            {
                "name": c,
                "dtype": dtypes.get(c, "unknown"),
                "null_count": nulls[c],
                "null_fraction": fraction(nulls[c], rows),
            }
            for c in columns
        ],
        "distinct_ids": {c: len(v) for c, v in ids.items()},
        "time_ranges": {
            c: {
                "min": tmin[c].isoformat() if c in tmin else None,
                "max": tmax[c].isoformat() if c in tmax else None,
                "unparsable": unparsable[c],
            }
            for c in times
        },
    }


def profile_all(ds: Dataset) -> list[dict[str, Any]]:
    return [profile_table(ds, spec.key) for spec in EXPECTED_TABLES]
