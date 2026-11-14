"""Clinical observation model (one recorded measurement)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, enum_column_type
from app.models.enums import MeasurementMethod, ObservationType, SourceDataset


class Observation(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A single measurement with its unit, timing and provenance.

    Timestamps:
      * ``charted_at``  - when the measurement was clinically taken (observation time).
      * ``recorded_at`` - when it was entered/became available in the source system.
        It can be later than ``charted_at``; it is nullable when the source does
        not provide it.
      * ``received_at`` - when MedSignal received it from a live feed (NULL otherwise).
      * ``created_at``  - when MedSignal stored the row (system time).

    Observations are append-only time series, always queried directly, so no ORM
    relationships are declared; integrity is enforced by the foreign keys.
    """

    __tablename__ = "observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            ondelete="CASCADE",
            name="fk_observations_icu_stay_patient",
        ),
        # Latest-per-type lookups for a patient.
        Index(
            "ix_observations_patient_type_charted_at",
            "patient_id",
            "observation_type",
            "charted_at",
        ),
        # Time-series reads within a stay (optionally filtered by type).
        Index(
            "ix_observations_stay_type_charted_at",
            "icu_stay_id",
            "observation_type",
            "charted_at",
        ),
        Index("ix_observations_stay_charted_at", "icu_stay_id", "charted_at"),
        # Idempotent ingestion: one row per source record. Source rows have no natural
        # key (timestamps/values are not unique), so the identifier is source-defined.
        UniqueConstraint(
            "source_dataset",
            "source_table",
            "source_row_identifier",
            name="uq_observations_source_record",
        ),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    icu_stay_id: Mapped[uuid.UUID | None] = mapped_column()
    observation_type: Mapped[ObservationType] = mapped_column(
        enum_column_type(ObservationType, "observation_type")
    )
    numeric_value: Mapped[float] = mapped_column(Double)
    # Unit exactly as provided by the source (e.g. "bpm", "mmHg", "°C"). Never converted silently.
    unit: Mapped[str] = mapped_column(String(32))
    charted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Provenance: originating system/dataset (e.g. "synthetic", "mimic-iv:chartevents").
    source: Mapped[str] = mapped_column(String(64))
    # Optional source-specific reference (e.g. item ID or row ID) for traceability.
    source_reference: Mapped[str | None] = mapped_column(String(128))

    # --- Provenance (backend-only; see docs/DATA_MODEL.md) --------------------------
    source_dataset: Mapped[SourceDataset] = mapped_column(
        enum_column_type(SourceDataset, "source_dataset"),
        default=SourceDataset.UNSPECIFIED,
        server_default=SourceDataset.UNSPECIFIED.value,
    )
    source_table: Mapped[str | None] = mapped_column(String(64))
    source_row_identifier: Mapped[str | None] = mapped_column(String(64))
    source_item_identifier: Mapped[str | None] = mapped_column(String(32))
    measurement_method: Mapped[MeasurementMethod] = mapped_column(
        enum_column_type(MeasurementMethod, "measurement_method"),
        default=MeasurementMethod.UNKNOWN,
        server_default=MeasurementMethod.UNKNOWN.value,
    )
    # Value and unit exactly as they appear in the source (text), never modified.
    original_value: Mapped[str | None] = mapped_column(String(64))
    original_unit: Mapped[str | None] = mapped_column(String(32))
    # Deterministic conversion to a canonical unit, or NULL if not safely convertible.
    normalized_value: Mapped[float | None] = mapped_column(Double)
    normalized_unit: Mapped[str | None] = mapped_column(String(32))
    normalization_rule: Mapped[str | None] = mapped_column(String(64))

    # When MedSignal itself received the value (integration feeds such as FHIR). NULL for
    # file-based datasets (MIMIC, synthetic seed), which have no receipt time.
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @staticmethod
    def available_at_expression() -> Any:
        """SQL expression for when a value could first have been seen *by MedSignal*.

        ``GREATEST(charted_at, COALESCE(recorded_at, charted_at),
        COALESCE(received_at, charted_at))``: availability is the recording time, never
        earlier than the charted time (some sources store values before the hour slot
        they are charted for) and never earlier than MedSignal's own receipt time when
        the value arrived through a live feed. Without ``received_at`` (MIMIC, synthetic)
        this is identical to ``GREATEST(charted_at, COALESCE(recorded_at, charted_at))``.
        """
        return func.greatest(
            Observation.charted_at,
            func.coalesce(Observation.recorded_at, Observation.charted_at),
            func.coalesce(Observation.received_at, Observation.charted_at),
        )

    # True when the source provided no recording time and recorded_at was set to charted_at.
    recorded_at_is_fallback: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
