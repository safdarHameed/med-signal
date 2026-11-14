"""Replay window: stay selection, validation and elapsed-time conversion."""

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidRequestError, NotFoundError
from app.models import IcuStay, Patient
from app.models.enums import SourceDataset
from app.replay.schemas import StayPosition


@dataclass(frozen=True)
class ReplayWindow:
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    patient_display_identifier: str
    stay_label: str
    unit_name: str
    source_dataset: SourceDataset
    admission: datetime
    discharge: datetime

    @property
    def duration_seconds(self) -> int:
        return math.floor((self.discharge - self.admission).total_seconds())

    def at(self, elapsed_seconds: int) -> datetime:
        """Stored-time instant corresponding to an elapsed replay time."""
        return self.admission + timedelta(seconds=elapsed_seconds)

    def elapsed_floor(self, ts: datetime) -> int:
        return math.floor((ts - self.admission).total_seconds())

    def elapsed_available(self, ts: datetime) -> int:
        """Availability in elapsed seconds, never before t=0 and rounded up, so a record
        reported as available at t is always included in the snapshot at t."""
        return max(0, math.ceil((ts - self.admission).total_seconds()))

    def position(self, ts: datetime) -> StayPosition:
        if ts < self.admission:
            return StayPosition.BEFORE_ADMISSION
        if ts > self.discharge:
            return StayPosition.AFTER_DISCHARGE
        return StayPosition.WITHIN_STAY

    def validate_elapsed(self, value: int, name: str = "t") -> int:
        if value < 0:
            raise InvalidRequestError(f"'{name}' must be >= 0 (elapsed seconds since admission).")
        if value > self.duration_seconds:
            raise InvalidRequestError(
                f"'{name}' exceeds the replay boundary ({self.duration_seconds} s).",
                details={name: value, "duration_seconds": self.duration_seconds},
            )
        return value


def _load(session: Session, stay_id: uuid.UUID) -> tuple[IcuStay, str] | None:
    row = session.execute(
        select(IcuStay, Patient.display_identifier)
        .join(Patient, Patient.id == IcuStay.patient_id)
        .where(IcuStay.id == stay_id)
    ).first()
    return None if row is None else (row[0], row[1])


def _window(stay: IcuStay, display: str, boundary: datetime) -> ReplayWindow:
    return ReplayWindow(
        stay_id=stay.id,
        patient_id=stay.patient_id,
        patient_display_identifier=display,
        stay_label=stay.admission_identifier,
        unit_name=stay.unit_name,
        source_dataset=stay.source_dataset,
        admission=stay.admission_time,
        discharge=boundary,
    )


def get_live_window(
    session: Session, stay_id: uuid.UUID, now: datetime, *, source_dataset: SourceDataset
) -> ReplayWindow:
    """Window for a live view: ends at discharge, or at ``now`` while the stay is active.

    Only stays of ``source_dataset`` are served (404 otherwise), so historical datasets
    can never be presented as live.
    """
    loaded = _load(session, stay_id)
    if loaded is None or loaded[0].source_dataset != source_dataset:
        raise NotFoundError(f"ICU stay {stay_id} was not found in this feed.")
    stay, display = loaded
    boundary = stay.discharge_time if stay.discharge_time is not None else now
    if boundary < stay.admission_time:
        raise ConflictError("This stay's admission time is in the future; nothing to show yet.")
    return _window(stay, display, boundary)


def get_window(
    session: Session, stay_id: uuid.UUID, *, patient_id: uuid.UUID | None = None
) -> ReplayWindow:
    """Load a replayable (completed) stay; 404 if missing or not the given patient's."""
    loaded = _load(session, stay_id)
    if loaded is None or (patient_id is not None and loaded[0].patient_id != patient_id):
        raise NotFoundError(f"ICU stay {stay_id} was not found for the requested patient.")
    stay, display = loaded
    if stay.discharge_time is None:
        raise ConflictError(
            "This ICU stay has no discharge time (still active); only completed stays can be "
            "replayed."
        )
    return _window(stay, display, stay.discharge_time)
