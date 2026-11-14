"""Data-quality and clinical-risk assessment models.

These tables store the *outputs* of future assessment services. No assessment
logic, scoring formula or clinical threshold is implemented here.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, enum_column_type
from app.models.enums import QualityStatus, RiskLevel
from app.models.observation import Observation

# Links a data-quality assessment to the exact observations it evaluated.
data_quality_assessment_observations = Table(
    "data_quality_assessment_observations",
    Base.metadata,
    Column(
        "assessment_id",
        ForeignKey("data_quality_assessments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "observation_id",
        ForeignKey("observations.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    ),
)


def _stay_patient_fk(table: str) -> ForeignKeyConstraint:
    """Composite FK: if a stay is referenced, it must belong to the same patient."""
    return ForeignKeyConstraint(
        ["icu_stay_id", "patient_id"],
        ["icu_stays.id", "icu_stays.patient_id"],
        ondelete="CASCADE",
        name=f"fk_{table}_icu_stay_patient",
    )


class DataQualityAssessment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Reliability assessment of a patient's observation set at a point in time."""

    __tablename__ = "data_quality_assessments"
    __table_args__ = (
        _stay_patient_fk("data_quality_assessments"),
        CheckConstraint(
            "reliability_score IS NULL OR (reliability_score >= 0 AND reliability_score <= 1)",
            name="reliability_score_range",
        ),
        Index("ix_dq_assessments_patient_assessment_time", "patient_id", "assessment_time"),
        Index("ix_dq_assessments_icu_stay_id", "icu_stay_id"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    icu_stay_id: Mapped[uuid.UUID | None] = mapped_column()
    # Point in time the assessment describes (simulation-aware, not wall-clock).
    assessment_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    freshness_status: Mapped[QualityStatus] = mapped_column(
        enum_column_type(QualityStatus, "freshness_status"),
        server_default=QualityStatus.NOT_ASSESSED.value,
    )
    completeness_status: Mapped[QualityStatus] = mapped_column(
        enum_column_type(QualityStatus, "completeness_status"),
        server_default=QualityStatus.NOT_ASSESSED.value,
    )
    plausibility_status: Mapped[QualityStatus] = mapped_column(
        enum_column_type(QualityStatus, "plausibility_status"),
        server_default=QualityStatus.NOT_ASSESSED.value,
    )
    consistency_status: Mapped[QualityStatus] = mapped_column(
        enum_column_type(QualityStatus, "consistency_status"),
        server_default=QualityStatus.NOT_ASSESSED.value,
    )
    # 0..1 when computed; NULL when not available.
    reliability_score: Mapped[float | None] = mapped_column(Double)
    # Structured findings, e.g. [{"dimension": "completeness", "code": "...", "message": "..."}].
    findings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Provenance of the method that produced the assessment.
    method_name: Mapped[str | None] = mapped_column(String(128))
    method_version: Mapped[str | None] = mapped_column(String(64))

    observations: Mapped[list[Observation]] = relationship(
        secondary=data_quality_assessment_observations,
        passive_deletes=True,
    )


class RiskAssessment(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Output of a future risk scoring / prediction service."""

    __tablename__ = "risk_assessments"
    __table_args__ = (
        _stay_patient_fk("risk_assessments"),
        CheckConstraint(
            "prediction_horizon_minutes IS NULL OR prediction_horizon_minutes > 0",
            name="prediction_horizon_positive",
        ),
        Index("ix_risk_assessments_patient_assessment_time", "patient_id", "assessment_time"),
        Index("ix_risk_assessments_icu_stay_id", "icu_stay_id"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    icu_stay_id: Mapped[uuid.UUID | None] = mapped_column()
    assessment_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    risk_level: Mapped[RiskLevel] = mapped_column(enum_column_type(RiskLevel, "risk_level"))
    # Scale depends on the producing model; deliberately unconstrained and nullable.
    risk_score: Mapped[float | None] = mapped_column(Double)
    prediction_horizon_minutes: Mapped[int | None] = mapped_column(Integer)
    model_name: Mapped[str | None] = mapped_column(String(128))
    model_version: Mapped[str | None] = mapped_column(String(64))
    # Structured explanation, e.g. [{"factor": "...", "contribution": 0.12, "detail": "..."}].
    contributing_factors: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
