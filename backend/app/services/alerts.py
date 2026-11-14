"""Alert retrieval (read-only).

Lifecycle changes (acknowledge/resolve/dismiss) are intentionally not exposed
yet; they will be added with an audited workflow that records ``AlertEvent``s.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import NotFoundError
from app.models import Alert
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    AlertStatus,
    AlertType,
    EvidenceState,
    SourceDataset,
)
from app.schemas.alert import AlertDetail, AlertRead
from app.schemas.common import Page, PaginationParams, SortOrder
from app.services.pagination import paginate_scalars


def list_alerts(
    session: Session,
    params: PaginationParams,
    *,
    patient_id: uuid.UUID | None = None,
    priorities: list[AlertPriority] | None = None,
    alert_types: list[AlertType] | None = None,
    statuses: list[AlertStatus] | None = None,
    sort_order: SortOrder = "desc",
    categories: list[AlertCategory] | None = None,
    source_datasets: list[SourceDataset] | None = None,
    icu_stay_id: uuid.UUID | None = None,
    evidence_states: list[EvidenceState] | None = None,
) -> Page[AlertRead]:
    stmt = select(Alert).options(joinedload(Alert.patient))
    if patient_id is not None:
        stmt = stmt.where(Alert.patient_id == patient_id)
    if priorities:
        stmt = stmt.where(Alert.priority.in_(priorities))
    if alert_types:
        stmt = stmt.where(Alert.alert_type.in_(alert_types))
    if statuses:
        stmt = stmt.where(Alert.status.in_(statuses))
    if categories:
        stmt = stmt.where(Alert.category.in_(categories))
    if source_datasets:
        stmt = stmt.where(Alert.source_dataset.in_(source_datasets))
    if icu_stay_id is not None:
        stmt = stmt.where(Alert.icu_stay_id == icu_stay_id)
    if evidence_states:
        stmt = stmt.where(Alert.evidence_state.in_(evidence_states))

    triggered = Alert.triggered_at.asc() if sort_order == "asc" else Alert.triggered_at.desc()
    stmt = stmt.order_by(triggered, Alert.id)

    items, total = paginate_scalars(session, stmt, params)
    return Page.build([AlertRead.from_model(a) for a in items], total=total, params=params)


def get_alert_detail(session: Session, alert_id: uuid.UUID) -> AlertDetail:
    alert = session.scalar(
        select(Alert)
        .where(Alert.id == alert_id)
        .options(
            joinedload(Alert.patient),
            joinedload(Alert.risk_assessment),
            joinedload(Alert.data_quality_assessment),
            selectinload(Alert.events),
        )
    )
    if alert is None:
        raise NotFoundError(f"Alert {alert_id} was not found.")
    return AlertDetail.from_model(alert)
