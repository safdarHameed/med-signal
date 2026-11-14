"""Historical replay endpoints (elapsed seconds relative to ICU admission)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.alert_engine.schemas import ReplayAlerts
from app.api.deps import DbSession
from app.api.responses import NOT_FOUND
from app.data_quality.schemas import DataQualityAssessment
from app.models.enums import SourceDataset
from app.replay import service
from app.replay.schemas import ReplayEvent, ReplayMetadata, ReplaySnapshot, ReplayStaySummary
from app.schemas.common import Page, PaginationParams, pagination_params

router = APIRouter(prefix="/replay", tags=["replay"])

PatientFilter = Annotated[
    uuid.UUID | None,
    Query(description="Optional: the stay must belong to this patient (else 404)."),
]


@router.get("/stays", response_model=Page[ReplayStaySummary], summary="List replayable ICU stays")
def list_stays(
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends(pagination_params)],
    source_dataset: Annotated[
        SourceDataset | None, Query(description="Restrict to one data source.")
    ] = None,
    search: Annotated[
        str | None, Query(max_length=64, description="Patient label, stay label or unit.")
    ] = None,
) -> Page[ReplayStaySummary]:
    return service.list_replayable_stays(
        db, pagination, source_dataset=source_dataset, search=search
    )


@router.get(
    "/stays/{stay_id}",
    response_model=ReplayMetadata,
    summary="Replay metadata and timeline boundaries for a stay",
    responses=NOT_FOUND,
)
def get_metadata(
    stay_id: uuid.UUID, db: DbSession, patient_id: PatientFilter = None
) -> ReplayMetadata:
    return service.get_metadata(db, stay_id, patient_id=patient_id)


@router.get(
    "/stays/{stay_id}/snapshot",
    response_model=ReplaySnapshot,
    summary="Everything available at elapsed time t",
    responses=NOT_FOUND,
)
def get_snapshot(
    stay_id: uuid.UUID,
    db: DbSession,
    t: Annotated[int, Query(description="Elapsed seconds since ICU admission (0..duration).")],
    since: Annotated[
        int | None,
        Query(description="Optional previous t; observations newly available in (since, t]."),
    ] = None,
    patient_id: PatientFilter = None,
) -> ReplaySnapshot:
    return service.get_snapshot(db, stay_id, t, since=since, patient_id=patient_id)


@router.get(
    "/stays/{stay_id}/events",
    response_model=Page[ReplayEvent],
    summary="Timeline events ordered by effective availability",
    responses=NOT_FOUND,
)
def list_events(
    stay_id: uuid.UUID,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends(pagination_params)],
    from_t: Annotated[int, Query(description="Window start (elapsed seconds).")] = 0,
    to_t: Annotated[int | None, Query(description="Window end; defaults to discharge.")] = None,
    kind: Annotated[
        list[Literal["observation", "treatment_segment"]] | None,
        Query(description="Repeat to select event kinds (default: both)."),
    ] = None,
    scope: Annotated[
        Literal["replay", "after_discharge"],
        Query(description="'after_discharge' lists events never visible in replay."),
    ] = "replay",
    patient_id: PatientFilter = None,
) -> Page[ReplayEvent]:
    return service.list_events(
        db,
        stay_id,
        pagination,
        from_t=from_t,
        to_t=to_t,
        scope=scope,
        kinds=set(kind) if kind else None,
        patient_id=patient_id,
    )


@router.get(
    "/stays/{stay_id}/quality",
    response_model=DataQualityAssessment,
    summary="Data-quality assessment at elapsed time t (also embedded in snapshots)",
    responses=NOT_FOUND,
)
def get_quality(
    stay_id: uuid.UUID,
    db: DbSession,
    t: Annotated[int, Query(description="Elapsed seconds since ICU admission (0..duration).")],
    patient_id: PatientFilter = None,
) -> DataQualityAssessment:
    return service.get_quality(db, stay_id, t, patient_id=patient_id)


@router.get(
    "/stays/{stay_id}/alerts",
    response_model=ReplayAlerts,
    summary="Alerts as they would have existed at elapsed time t (reconstructed)",
    responses=NOT_FOUND,
)
def get_alerts(
    stay_id: uuid.UUID,
    db: DbSession,
    t: Annotated[int, Query(description="Elapsed seconds since ICU admission (0..duration).")],
    patient_id: PatientFilter = None,
) -> ReplayAlerts:
    return service.get_alerts(db, stay_id, t, patient_id=patient_id)
