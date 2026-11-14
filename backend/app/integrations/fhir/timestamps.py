"""Strict parsing of FHIR ``instant`` / ``dateTime`` values.

FHIR requires a timezone offset whenever a time is present. MedSignal never assumes a
timezone and never substitutes the current time: a value without an offset, or with only
date precision, is rejected and the resource is quarantined by the caller.
"""

import re
from datetime import UTC, datetime

# YYYY-MM-DDThh:mm:ss(.fff...)?(Z|+hh:mm|-hh:mm)
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$")
_NAIVE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?$")


class TimestampError(ValueError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def parse_fhir_datetime(value: object) -> datetime:
    """Return an aware UTC datetime, or raise TimestampError with a machine reason."""
    if not isinstance(value, str) or not value:
        raise TimestampError("missing_timestamp")
    if _NAIVE.match(value):
        raise TimestampError("missing_timezone")
    if not _DATETIME.match(value):
        # Date-only or year/month precision cannot be placed on a timeline.
        raise TimestampError("imprecise_or_invalid_timestamp")
    text = value.replace("Z", "+00:00")
    # Python accepts at most 6 fractional digits.
    match = re.match(r"^(.*?\.\d{6})\d+(.*)$", text)
    if match:
        text = match.group(1) + match.group(2)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimestampError("imprecise_or_invalid_timestamp") from exc
    if parsed.tzinfo is None:  # pragma: no cover - regex guarantees an offset
        raise TimestampError("missing_timezone")
    return parsed.astimezone(UTC)


def format_fhir_instant(value: datetime) -> str:
    """Aware datetime -> FHIR instant (UTC, millisecond precision)."""
    if value.tzinfo is None:
        raise ValueError("naive datetime")
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
