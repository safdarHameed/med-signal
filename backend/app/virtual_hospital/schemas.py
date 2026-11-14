"""Virtual Hospital API schemas (no raw FHIR identifiers, no free text from resources)."""

import uuid
from datetime import datetime

from pydantic import Field

from app.replay.schemas import ReplaySnapshot
from app.schemas.common import ApiModel


class VirtualStay(ApiModel):
    stay_id: uuid.UUID
    patient_id: uuid.UUID
    patient_display_identifier: str = Field(description="Pseudonym, e.g. VH-BED-02.")
    stay_label: str
    unit_name: str
    is_active: bool
    elapsed_seconds: int = Field(ge=0, description="Since admission (to discharge if ended).")
    available_observation_count: int = Field(ge=0)
    seconds_since_last_observation: int | None = Field(
        default=None, description="Since the most recent value became available to MedSignal."
    )


class LiveSnapshot(ReplaySnapshot):
    """Replay snapshot of a simulated stay at ``as_of`` (= now, or discharge if ended).

    ``elapsed_seconds`` is measured from admission; pass it back as ``since`` on the next
    poll to receive only what arrived in between.
    """

    as_of: datetime
    is_active: bool
