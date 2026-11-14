"""Timestamp convention for MIMIC-IV source times.

MIMIC-IV times are *naive* and *date-shifted per patient* (years ~2110-2202). They are
not real calendar dates and carry no time zone. MedSignal stores timestamps as
``timestamptz``; the convention is:

    A naive MIMIC timestamp is stored as the identical wall-clock value labelled UTC.

UTC is a storage label only; source times are timezone-naive and date-shifted, not real
UTC instants.

No time-zone conversion is applied, so ``stored_value AT TIME ZONE 'UTC'`` reproduces
the source text exactly. Calendar dates remain meaningless; only intervals within a
patient are interpretable. Replay (later task) must use elapsed time relative to ICU
admission, never comparisons with wall-clock "now" or across patients.
"""

import pandas as pd

UTC_STORAGE_LABEL_NOTE = (
    "UTC is a storage label only; source times are timezone-naive and date-shifted, "
    "not real UTC instants."
)
SOURCE_TIMEZONE_CONVENTION = (
    "Naive source time stored unchanged with a UTC label. " + UTC_STORAGE_LABEL_NOTE
)


def to_utc_labelled(values: pd.Series) -> pd.Series:
    """Parse naive source timestamps; unparsable values become NaT (reported as rejects)."""
    parsed = pd.to_datetime(values, errors="coerce")
    if getattr(parsed.dt, "tz", None) is not None:
        raise ValueError("Expected naive source timestamps; found timezone-aware values.")
    return parsed.dt.tz_localize("UTC")
