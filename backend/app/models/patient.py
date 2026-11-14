"""Patient and ICU stay models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, enum_column_type
from app.models.enums import SourceDataset


def _source_dataset_column() -> Mapped[SourceDataset]:
    return mapped_column(
        enum_column_type(SourceDataset, "source_dataset"),
        default=SourceDataset.UNSPECIFIED,
        server_default=SourceDataset.UNSPECIFIED.value,
    )


class Patient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A pseudonymous patient record. No direct identifiers (names, contact details)."""

    __tablename__ = "patients"
    __table_args__ = (
        # Idempotent ingestion key: one MedSignal patient per source patient per dataset.
        UniqueConstraint(
            "source_dataset",
            "source_patient_identifier",
            name="uq_patients_source_dataset_source_patient_identifier",
        ),
    )

    # Pseudonymous MedSignal identifier (never a raw source ID). Stable across loads.
    patient_identifier: Mapped[str] = mapped_column(String(64), unique=True)
    # Short human-readable label shown in the UI.
    display_identifier: Mapped[str] = mapped_column(String(64), unique=True)
    # Provenance. The raw source ID is backend-only: never exposed by API schemas.
    source_dataset: Mapped[SourceDataset] = _source_dataset_column()
    source_patient_identifier: Mapped[str | None] = mapped_column(String(64))

    stays: Mapped[list[IcuStay]] = relationship(
        back_populates="patient",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="desc(IcuStay.admission_time)",
    )


class IcuStay(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One ICU admission. A patient may have many stays."""

    __tablename__ = "icu_stays"
    __table_args__ = (
        # Target for composite FKs that guarantee child rows reference a stay
        # belonging to the same patient.
        UniqueConstraint("id", "patient_id", name="uq_icu_stays_id_patient_id"),
        CheckConstraint(
            "discharge_time IS NULL OR discharge_time >= admission_time",
            name="discharge_after_admission",
        ),
        Index("ix_icu_stays_patient_id_admission_time", "patient_id", "admission_time"),
        UniqueConstraint(
            "source_dataset",
            "source_stay_identifier",
            name="uq_icu_stays_source_dataset_source_stay_identifier",
        ),
    )

    # Indexed via ix_icu_stays_patient_id_admission_time (leading column).
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    # Source admission/stay identifier (e.g. a dataset stay ID). Unique across patients.
    admission_identifier: Mapped[str] = mapped_column(String(64), unique=True)
    unit_name: Mapped[str] = mapped_column(String(128), index=True)
    admission_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    discharge_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Provenance (backend-only). source_dataset namespaces the uniqueness of stay IDs.
    source_dataset: Mapped[SourceDataset] = _source_dataset_column()
    source_stay_identifier: Mapped[str | None] = mapped_column(String(64))
    source_admission_identifier: Mapped[str | None] = mapped_column(String(64))

    patient: Mapped[Patient] = relationship(back_populates="stays")
