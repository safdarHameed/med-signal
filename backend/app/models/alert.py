"""Alert and alert audit-event models.

Alerts are produced by a future alert decision engine; no generation or
escalation rules exist yet. Lifecycle changes will be made through an audited
workflow that writes an ``AlertEvent`` for every transition.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    enum_column_type,
)
from app.models.assessment import DataQualityAssessment, RiskAssessment
from app.models.enums import (
    AlertCategory,
    AlertEventType,
    AlertPriority,
    AlertStatus,
    AlertType,
    EvidenceState,
    SourceDataset,
)
from app.models.patient import Patient


class Alert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["icu_stay_id", "patient_id"],
            ["icu_stays.id", "icu_stays.patient_id"],
            ondelete="CASCADE",
            name="fk_alerts_icu_stay_patient",
        ),
        CheckConstraint(
            "acknowledged_at IS NULL OR acknowledged_at >= triggered_at",
            name="acknowledged_after_triggered",
        ),
        CheckConstraint(
            "resolved_at IS NULL OR resolved_at >= triggered_at",
            name="resolved_after_triggered",
        ),
        CheckConstraint(
            "status <> 'NEW' OR (acknowledged_at IS NULL AND resolved_at IS NULL)",
            name="new_has_no_lifecycle_times",
        ),
        CheckConstraint(
            "status <> 'RESOLVED' OR resolved_at IS NOT NULL",
            name="resolved_has_resolved_at",
        ),
        Index("ix_alerts_triggered_at", "triggered_at"),
        Index("ix_alerts_patient_triggered_at", "patient_id", "triggered_at"),
        Index("ix_alerts_status_priority_triggered_at", "status", "priority", "triggered_at"),
        Index("ix_alerts_icu_stay_id", "icu_stay_id"),
        Index("ix_alerts_source_category_status", "source_dataset", "category", "status"),
        # One alert per alert-engine episode (idempotent materialization). Legacy/manual
        # alerts have no episode key (NULLs never conflict).
        UniqueConstraint("icu_stay_id", "episode_key", name="uq_alerts_stay_episode"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"))
    icu_stay_id: Mapped[uuid.UUID | None] = mapped_column()
    alert_type: Mapped[AlertType] = mapped_column(enum_column_type(AlertType, "alert_type"))
    priority: Mapped[AlertPriority] = mapped_column(
        enum_column_type(AlertPriority, "alert_priority")
    )
    status: Mapped[AlertStatus] = mapped_column(
        enum_column_type(AlertStatus, "alert_status"),
        default=AlertStatus.NEW,
        server_default=AlertStatus.NEW.value,
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str | None] = mapped_column(Text)
    # Evidence links; kept (as NULL) if an assessment is ever removed.
    risk_assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("risk_assessments.id", ondelete="SET NULL"), index=True
    )
    data_quality_assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("data_quality_assessments.id", ondelete="SET NULL"), index=True
    )
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # --- Alert-engine context (Phase 11). NULL for legacy/seeded alerts. ----------
    category: Mapped[AlertCategory | None] = mapped_column(
        enum_column_type(AlertCategory, "alert_category")
    )
    source_dataset: Mapped[SourceDataset] = mapped_column(
        enum_column_type(SourceDataset, "source_dataset"),
        default=SourceDataset.UNSPECIFIED,
        server_default=SourceDataset.UNSPECIFIED.value,
    )
    rule_id: Mapped[str | None] = mapped_column(String(64))
    rule_version: Mapped[str | None] = mapped_column(String(32))
    # Stable episode identity: rule + scope + condition onset (see alert_engine/episodes).
    episode_key: Mapped[str | None] = mapped_column(String(200))
    evidence_state: Mapped[EvidenceState | None] = mapped_column(
        enum_column_type(EvidenceState, "evidence_state")
    )
    # Triggering observation(s) and quality findings at onset and latest evaluation
    # (internal ids, values, times; never raw source identifiers).
    evidence: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    condition_last_met_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    condition_cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    patient: Mapped[Patient] = relationship()
    risk_assessment: Mapped[RiskAssessment | None] = relationship()
    data_quality_assessment: Mapped[DataQualityAssessment | None] = relationship()
    events: Mapped[list[AlertEvent]] = relationship(
        back_populates="alert",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AlertEvent.occurred_at",
    )


class AlertEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Append-only audit record of an alert lifecycle event."""

    __tablename__ = "alert_events"
    __table_args__ = (Index("ix_alert_events_alert_occurred_at", "alert_id", "occurred_at"),)

    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"))
    event_type: Mapped[AlertEventType] = mapped_column(
        enum_column_type(AlertEventType, "alert_event_type")
    )
    description: Mapped[str] = mapped_column(Text)
    # ``metadata`` is reserved by SQLAlchemy's declarative API, hence the attribute name.
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    alert: Mapped[Alert] = relationship(back_populates="events")
