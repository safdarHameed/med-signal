"""FHIR integration bookkeeping (not clinical data).

``fhir_resource_receipts`` is the ingestion ledger: one row per received resource
*version*, identified by (source system, resource type, logical id, version id). It makes
polling idempotent and restart-safe, records quarantined/unmapped resources with a
reason, and carries the polling cursor (``max(source_last_updated)``).

``fhir_sync_runs`` records each polling run for feed-status reporting.

Neither table holds clinical values; normalized data lives in patients / icu_stays /
observations. Resource ids here are synthetic server ids, but they are still raw source
identifiers and are never returned by public APIs.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, enum_column_type
from app.models.enums import FhirReceiptOutcome, FhirSyncStatus


class FhirResourceReceipt(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "fhir_resource_receipts"
    __table_args__ = (
        UniqueConstraint(
            "source_system",
            "resource_type",
            "resource_id",
            "version_id",
            name="uq_fhir_resource_receipts_version",
        ),
        Index(
            "ix_fhir_resource_receipts_cursor",
            "source_system",
            "resource_type",
            "source_last_updated",
        ),
        Index("ix_fhir_resource_receipts_outcome", "source_system", "outcome"),
    )

    # Logical identity of the FHIR server (configured; independent of the URL used).
    source_system: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[str] = mapped_column(String(64))
    version_id: Mapped[str] = mapped_column(String(64))
    # meta.lastUpdated of this version (server time when it became retrievable).
    source_last_updated: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When MedSignal received this version.
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[FhirReceiptOutcome] = mapped_column(
        enum_column_type(FhirReceiptOutcome, "fhir_receipt_outcome")
    )
    # Machine-readable reason (e.g. "missing_timezone", "unmapped_code").
    reason: Mapped[str | None] = mapped_column(String(64))
    # Non-identifying diagnostic context (codes, units, statuses); never the full resource.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Normalized records produced from this version (observation ids, patient/stay id).
    target_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)


class FhirSyncRun(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "fhir_sync_runs"
    __table_args__ = (Index("ix_fhir_sync_runs_source_started", "source_system", "started_at"),)

    source_system: Mapped[str] = mapped_column(String(128))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[FhirSyncStatus] = mapped_column(
        enum_column_type(FhirSyncStatus, "fhir_sync_status")
    )
    resources_received: Mapped[int] = mapped_column(Integer, default=0)
    # Per-outcome counts, e.g. {"INGESTED": 12, "QUARANTINED": 1}.
    outcome_counts: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    # Short, sanitized error category/message (never resource contents).
    error: Mapped[str | None] = mapped_column(String(256))
