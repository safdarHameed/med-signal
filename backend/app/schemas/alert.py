"""Response schemas for alerts and their audit history."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from app.alert_engine.schemas import RuleInfo, rule_info
from app.models.alert import Alert, AlertEvent
from app.models.enums import (
    AlertCategory,
    AlertEventType,
    AlertPriority,
    AlertStatus,
    AlertType,
    EvidenceState,
    SourceDataset,
)
from app.schemas.clinical import DataQualityAssessmentRead, RiskAssessmentRead
from app.schemas.common import ApiModel


class AlertEventRead(ApiModel):
    id: uuid.UUID
    event_type: AlertEventType
    description: str
    metadata: dict[str, Any]
    occurred_at: datetime

    @classmethod
    def from_model(cls, event: AlertEvent) -> "AlertEventRead":
        return cls(
            id=event.id,
            event_type=event.event_type,
            description=event.description,
            metadata=event.event_metadata,
            occurred_at=event.occurred_at,
        )


class AlertRead(ApiModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_display_identifier: str
    icu_stay_id: uuid.UUID | None
    alert_type: AlertType
    priority: AlertPriority
    status: AlertStatus
    title: str
    description: str
    explanation: str | None
    risk_assessment_id: uuid.UUID | None
    data_quality_assessment_id: uuid.UUID | None
    triggered_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # --- Alert engine (Phase 11); null for legacy/seeded alerts ---------------------
    category: AlertCategory | None = Field(
        default=None, description="CLINICAL_OBSERVATION or DATA_VERIFICATION (never mixed)."
    )
    source_dataset: SourceDataset = SourceDataset.UNSPECIFIED
    simulated: bool = Field(
        default=False, description="True for Virtual Hospital (simulated) alerts."
    )
    rule_id: str | None = None
    rule_version: str | None = None
    evidence_state: EvidenceState | None = None
    condition_last_met_at: datetime | None = None
    condition_cleared_at: datetime | None = None

    @classmethod
    def from_model(cls, alert: Alert) -> "AlertRead":
        return cls(
            **_alert_fields(alert),
        )


class AlertDetail(AlertRead):
    risk_assessment: RiskAssessmentRead | None = Field(description="Linked risk assessment.")
    data_quality_assessment: DataQualityAssessmentRead | None = Field(
        description="Linked data-quality assessment."
    )
    events: list[AlertEventRead] = Field(description="Audit history, oldest first.")
    evidence: dict[str, Any] = Field(
        default_factory=dict,
        description="Alert-engine evidence: triggering observations (internal ids, values, "
        "charted/recorded/received/available times), quality findings and notes, at onset "
        "and at the latest evaluation. Empty for legacy alerts.",
    )
    rule: RuleInfo | None = Field(default=None, description="Rule definition (engine alerts).")
    allowed_actions: list[str] = Field(
        default_factory=list, description="Lifecycle actions currently permitted."
    )

    @classmethod
    def from_model(cls, alert: Alert) -> "AlertDetail":
        return cls(
            **_alert_fields(alert),
            risk_assessment=(
                RiskAssessmentRead.model_validate(alert.risk_assessment)
                if alert.risk_assessment
                else None
            ),
            data_quality_assessment=(
                DataQualityAssessmentRead.model_validate(alert.data_quality_assessment)
                if alert.data_quality_assessment
                else None
            ),
            events=[AlertEventRead.from_model(e) for e in alert.events],
            evidence=alert.evidence or {},
            rule=rule_info(alert.rule_id) if alert.rule_id else None,
            allowed_actions=allowed_actions(alert),
        )


def allowed_actions(alert: Alert) -> list[str]:
    """NEW -> acknowledge/resolve; ACKNOWLEDGED -> resolve. Engine alerts can be resolved
    only once their condition has cleared. RESOLVED/DISMISSED are terminal."""
    actions = []
    if alert.status == AlertStatus.NEW:
        actions.append("acknowledge")
    if alert.status in (AlertStatus.NEW, AlertStatus.ACKNOWLEDGED) and (
        alert.rule_id is None or alert.condition_cleared_at is not None
    ):
        actions.append("resolve")
    return actions


def _alert_fields(alert: Alert) -> dict[str, Any]:
    return {
        "id": alert.id,
        "patient_id": alert.patient_id,
        "patient_display_identifier": alert.patient.display_identifier,
        "icu_stay_id": alert.icu_stay_id,
        "alert_type": alert.alert_type,
        "priority": alert.priority,
        "status": alert.status,
        "title": alert.title,
        "description": alert.description,
        "explanation": alert.explanation,
        "risk_assessment_id": alert.risk_assessment_id,
        "data_quality_assessment_id": alert.data_quality_assessment_id,
        "triggered_at": alert.triggered_at,
        "acknowledged_at": alert.acknowledged_at,
        "resolved_at": alert.resolved_at,
        "created_at": alert.created_at,
        "updated_at": alert.updated_at,
        "category": alert.category,
        "source_dataset": alert.source_dataset,
        "simulated": alert.source_dataset == SourceDataset.VIRTUAL_HOSPITAL,
        "rule_id": alert.rule_id,
        "rule_version": alert.rule_version,
        "evidence_state": alert.evidence_state,
        "condition_last_met_at": alert.condition_last_met_at,
        "condition_cleared_at": alert.condition_cleared_at,
    }
