"""Treatment (medication / infusion) events.

One row per *source record*. For MIMIC-IV ``inputevents`` a record is one rate segment
of an order: rate changes, pauses and stops produce new rows linked by the source order
identifiers. Rows are stored as-is; grouping segments into treatment courses or deriving
initiation labels is deliberately left to a later, documented research step.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, enum_column_type
from app.models.enums import SourceDataset


class TreatmentEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "treatment_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            ondelete="CASCADE",
            name="fk_treatment_events_icu_stay_patient",
        ),
        UniqueConstraint(
            "source_dataset",
            "source_table",
            "source_row_identifier",
            name="uq_treatment_events_source_record",
        ),
        CheckConstraint("end_time IS NULL OR end_time >= start_time", name="end_after_start"),
        Index("ix_treatment_events_patient_start", "patient_id", "start_time"),
        Index("ix_treatment_events_stay_start", "icu_stay_id", "start_time"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    icu_stay_id: Mapped[uuid.UUID | None] = mapped_column()

    source_dataset: Mapped[SourceDataset] = mapped_column(
        enum_column_type(SourceDataset, "source_dataset"),
        default=SourceDataset.UNSPECIFIED,
        server_default=SourceDataset.UNSPECIFIED.value,
    )
    source_table: Mapped[str] = mapped_column(String(64))
    source_row_identifier: Mapped[str] = mapped_column(String(64))
    source_item_identifier: Mapped[str] = mapped_column(String(32))
    # Source order links (backend provenance; not unique on their own).
    source_order_identifier: Mapped[str | None] = mapped_column(String(32))
    source_link_order_identifier: Mapped[str | None] = mapped_column(String(32))

    medication_name: Mapped[str] = mapped_column(String(128))
    # Source representation, e.g. "Continuous Med" vs "Drug Push"; never assumed.
    administration_category: Mapped[str | None] = mapped_column(String(64))
    # Source status of this segment, e.g. "ChangeDose/Rate", "Paused", "FinishedRunning".
    status: Mapped[str | None] = mapped_column(String(64))

    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the record became available in the source system (availability time).
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @staticmethod
    def available_at_expression() -> Any:
        """SQL expression for when the event could first have been seen.

        ``GREATEST(start_time, COALESCE(recorded_at, start_time))``: availability is the
        recording time, but never earlier than the start time (some source rows are stored
        before their start time). Computed at query time; stored values are never changed.
        """
        return func.greatest(
            TreatmentEvent.start_time,
            func.coalesce(TreatmentEvent.recorded_at, TreatmentEvent.start_time),
        )

    # Original values and units, unconverted.
    original_rate: Mapped[float | None] = mapped_column(Double)
    original_unit: Mapped[str | None] = mapped_column(String(32))
    original_amount: Mapped[float | None] = mapped_column(Double)
    original_amount_unit: Mapped[str | None] = mapped_column(String(32))
