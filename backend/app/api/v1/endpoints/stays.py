import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.api.deps import DbSession
from app.api.responses import NOT_FOUND
from app.models.enums import ObservationType
from app.schemas.clinical import IcuStayRead, ObservationRead
from app.schemas.common import Page, PaginationParams, SortOrder, pagination_params
from app.services import observations as observation_service
from app.services import patients as patient_service

router = APIRouter(prefix="/stays", tags=["icu-stays"])


@router.get(
    "/{stay_id}", response_model=IcuStayRead, summary="Get an ICU stay", responses=NOT_FOUND
)
def get_stay(stay_id: uuid.UUID, db: DbSession) -> IcuStayRead:
    return IcuStayRead.model_validate(patient_service.get_stay_or_404(db, stay_id))


@router.get(
    "/{stay_id}/observations",
    response_model=Page[ObservationRead],
    summary="List observations for an ICU stay",
    responses=NOT_FOUND,
)
def list_stay_observations(
    stay_id: uuid.UUID,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends(pagination_params)],
    observation_type: Annotated[
        list[ObservationType] | None,
        Query(alias="type", description="Observation type filter. Repeat for several types."),
    ] = None,
    start: Annotated[
        AwareDatetime | None, Query(description="Inclusive lower bound on charted_at.")
    ] = None,
    end: Annotated[
        AwareDatetime | None, Query(description="Exclusive upper bound on charted_at.")
    ] = None,
    sort_order: Annotated[SortOrder, Query(description="Order by charted_at.")] = "asc",
) -> Page[ObservationRead]:
    return observation_service.list_stay_observations(
        db,
        stay_id,
        pagination,
        observation_types=observation_type,
        start=start,
        end=end,
        sort_order=sort_order,
    )
