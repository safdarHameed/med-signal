import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.alert_engine import lifecycle
from app.alert_engine.schemas import LifecycleRequest, Ruleset, ruleset
from app.api.deps import DbSession, SettingsDep
from app.api.responses import NOT_FOUND
from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.models.enums import (
    AlertCategory,
    AlertPriority,
    AlertStatus,
    AlertType,
    EvidenceState,
    SourceDataset,
)
from app.schemas.alert import AlertDetail, AlertRead
from app.schemas.common import Page, PaginationParams, SortOrder, pagination_params
from app.services import alerts as alert_service

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=Page[AlertRead], summary="List alerts")
def list_alerts(
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends(pagination_params)],
    patient_id: Annotated[
        uuid.UUID | None, Query(description="Only alerts for this patient.")
    ] = None,
    priority: Annotated[
        list[AlertPriority] | None, Query(description="Repeat to match several priorities.")
    ] = None,
    alert_type: Annotated[
        list[AlertType] | None, Query(description="Repeat to match several alert types.")
    ] = None,
    alert_status: Annotated[
        list[AlertStatus] | None,
        Query(alias="status", description="Repeat to match several statuses."),
    ] = None,
    sort_order: Annotated[SortOrder, Query(description="Order by triggered_at.")] = "desc",
    category: Annotated[
        list[AlertCategory] | None,
        Query(description="CLINICAL_OBSERVATION and/or DATA_VERIFICATION."),
    ] = None,
    source_dataset: Annotated[
        list[SourceDataset] | None, Query(description="Restrict to data sources.")
    ] = None,
    icu_stay_id: Annotated[uuid.UUID | None, Query(description="Only this ICU stay.")] = None,
    evidence_state: Annotated[
        list[EvidenceState] | None, Query(description="Alert-engine evidence state.")
    ] = None,
) -> Page[AlertRead]:
    return alert_service.list_alerts(
        db,
        pagination,
        patient_id=patient_id,
        priorities=priority,
        alert_types=alert_type,
        statuses=alert_status,
        sort_order=sort_order,
        categories=category,
        source_datasets=source_dataset,
        icu_stay_id=icu_stay_id,
        evidence_states=evidence_state,
    )


@router.get("/rules", response_model=Ruleset, summary="Experimental alert ruleset")
def list_rules() -> Ruleset:
    return ruleset()


@router.get(
    "/{alert_id}",
    response_model=AlertDetail,
    summary="Get an alert with linked assessments and audit history",
    responses=NOT_FOUND,
)
def get_alert(alert_id: uuid.UUID, db: DbSession) -> AlertDetail:
    return alert_service.get_alert_detail(db, alert_id)


def _require_writes(settings: Settings) -> None:
    # No authentication exists yet: lifecycle writes are refused outside development/test.
    if settings.is_production:
        raise PermissionDeniedError(
            "Alert lifecycle changes are disabled: this prototype has no authentication."
        )


@router.post(
    "/{alert_id}/acknowledge",
    response_model=AlertDetail,
    summary="Acknowledge a NEW alert (does not resolve it)",
    responses=NOT_FOUND,
)
def acknowledge_alert(
    alert_id: uuid.UUID,
    db: DbSession,
    settings: SettingsDep,
    body: LifecycleRequest | None = None,
) -> AlertDetail:
    _require_writes(settings)
    lifecycle.acknowledge(db, alert_id, note=body.note if body else None)
    return alert_service.get_alert_detail(db, alert_id)


@router.post(
    "/{alert_id}/resolve",
    response_model=AlertDetail,
    summary="Resolve an alert (engine alerts: only after the condition has cleared)",
    responses=NOT_FOUND,
)
def resolve_alert(
    alert_id: uuid.UUID,
    db: DbSession,
    settings: SettingsDep,
    body: LifecycleRequest | None = None,
) -> AlertDetail:
    _require_writes(settings)
    lifecycle.resolve(db, alert_id, note=body.note if body else None)
    return alert_service.get_alert_detail(db, alert_id)
