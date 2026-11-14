"""Virtual Hospital endpoints: simulated FHIR-fed stays (local, synthetic data only)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.api.responses import NOT_FOUND
from app.core.config import get_settings
from app.integrations.fhir.status import FeedStatus
from app.virtual_hospital import service
from app.virtual_hospital.schemas import LiveSnapshot, VirtualStay

router = APIRouter(prefix="/virtual-hospital", tags=["virtual-hospital"])


@router.get("/feed", response_model=FeedStatus, summary="Simulated FHIR feed status")
def get_feed(db: DbSession) -> FeedStatus:
    return service.get_feed_status(db, get_settings())


@router.get("/stays", response_model=list[VirtualStay], summary="Virtual Hospital stays")
def list_stays(db: DbSession) -> list[VirtualStay]:
    return service.list_stays(db)


@router.get(
    "/stays/{stay_id}/live",
    response_model=LiveSnapshot,
    summary="What MedSignal has received for a simulated stay, as of now",
    responses=NOT_FOUND,
)
def get_live(
    stay_id: uuid.UUID,
    db: DbSession,
    since: Annotated[
        int | None,
        Query(ge=0, description="Previous elapsed_seconds; returns values that arrived since."),
    ] = None,
) -> LiveSnapshot:
    return service.get_live_snapshot(db, stay_id, since=since)
