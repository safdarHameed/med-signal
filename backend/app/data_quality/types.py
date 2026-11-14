"""Engine input/output primitives (source-independent)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.models import Observation
from app.models.enums import MeasurementMethod, ObservationType, SourceDataset


class QualityLevel(StrEnum):
    """Status of a dimension or of the overall assessment."""

    GOOD = "GOOD"
    WARNING = "WARNING"
    FAIL = "FAIL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NOT_ASSESSED = "NOT_ASSESSED"


class Severity(StrEnum):
    INFO = "INFO"  # context, never changes a status
    WARNING = "WARNING"
    FAIL = "FAIL"


# Ordering used to combine results: the most severe assessed result wins.
SEVERITY_RANK = {QualityLevel.FAIL: 3, QualityLevel.WARNING: 2, QualityLevel.GOOD: 1}


@dataclass(frozen=True)
class ObsView:
    """Read-only view of a stored observation, as the engine needs it."""

    id: uuid.UUID
    observation_type: ObservationType
    measurement_method: MeasurementMethod
    value: float
    unit: str
    normalized_value: float | None
    normalized_unit: str | None
    charted_at: datetime
    recorded_at: datetime | None
    recorded_at_is_fallback: bool
    received_at: datetime | None
    source_dataset: SourceDataset
    source_table: str | None
    source_item_identifier: str | None

    @property
    def available_at(self) -> datetime:
        """Mirrors Observation.available_at_expression()."""
        return max(
            self.charted_at,
            self.recorded_at or self.charted_at,
            self.received_at or self.charted_at,
        )

    @classmethod
    def from_model(cls, o: Observation) -> "ObsView":
        return cls(
            id=o.id,
            observation_type=o.observation_type,
            measurement_method=o.measurement_method,
            value=o.numeric_value,
            unit=o.unit,
            normalized_value=o.normalized_value,
            normalized_unit=o.normalized_unit,
            charted_at=o.charted_at,
            recorded_at=o.recorded_at,
            recorded_at_is_fallback=o.recorded_at_is_fallback,
            received_at=o.received_at,
            source_dataset=o.source_dataset,
            source_table=o.source_table,
            source_item_identifier=o.source_item_identifier,
        )


def sort_key(o: ObsView) -> tuple[Any, ...]:
    """Total, deterministic order: latest charted first, then latest recorded, then id."""
    recorded = o.recorded_at or o.charted_at
    return (-o.charted_at.timestamp(), -recorded.timestamp(), str(o.id))


def latest_by_type_and_method(
    observations: list[ObsView],
) -> dict[tuple[ObservationType, MeasurementMethod], ObsView]:
    latest: dict[tuple[ObservationType, MeasurementMethod], ObsView] = {}
    for o in sorted(observations, key=sort_key):
        latest.setdefault((o.observation_type, o.measurement_method), o)
    return latest
