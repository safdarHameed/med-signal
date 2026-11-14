"""Small aggregate-statistics helpers (no row-level output)."""

from typing import Any

import numpy as np
import pandas as pd

PERCENTILES = (0.0, 0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99, 1.0)


def describe(values: Any, *, decimals: int = 2) -> dict[str, Any]:
    """Count + percentile summary of a numeric array/series (NaN ignored)."""
    arr = pd.to_numeric(pd.Series(values), errors="coerce").dropna().to_numpy(dtype=float)
    if arr.size == 0:
        return {"n": 0}
    qs = np.quantile(arr, PERCENTILES)
    labels = ["min", "p01", "p05", "p25", "median", "p75", "p95", "p99", "max"]
    out: dict[str, Any] = {"n": int(arr.size), "mean": round(float(arr.mean()), decimals)}
    out.update({k: round(float(v), decimals) for k, v in zip(labels, qs, strict=True)})
    return out


def fraction(part: int, whole: int, decimals: int = 4) -> float | None:
    return round(part / whole, decimals) if whole else None


def top_counts(series: pd.Series, n: int = 10) -> dict[str, int]:
    """Value counts of a *categorical, non-identifying* column (e.g. units, statuses)."""
    counts = series.fillna("<null>").astype(str).value_counts().head(n)
    return {str(k): int(v) for k, v in counts.items()}
