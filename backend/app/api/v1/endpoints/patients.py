import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.api.deps import DbSession
from app.api.responses import NOT_FOUND
from app.models.enums import RiskLevel
from app.schemas.clinical import (
    IcuStayRead,
    LatestDataQualityResponse,
    LatestObservationsResponse,
    LatestRiskAssessmentResponse,
    PatientDetail,
    PatientListItem,
)
from app.schemas.common import Page, PaginationParams, pagination_params
from app.services import assessments as assessment_service
from app.services import observations as observation_service
from app.services import patients as patient_service

router = APIRouter(prefix="/patients", tags=["patients"])

AsOf = Annotated[
    AwareDatetime | None,
    Query(
        description=(
            "Optional ISO 8601 timestamp with timezone. Only data available at or before "
            "this time is considered (supports historical replay)."
        )
    ),
]


@router.get("", response_model=Page[PatientListItem], summary="List patients")
def list_patients(
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends(pagination_params)],
    search: Annotated[
        str | None,
        Query(max_length=64, description="Substring of patient or display identifier."),
    ] = None,
    risk_level: Annotated[
        list[RiskLevel] | None,
        Query(description="Latest risk level filter. Repeat to match several levels."),
    ] = None,
    unit: Annotated[
        str | None,
        Query(max_length=128, description="Unit of the patient's latest ICU stay (exact)."),
    ] = None,
) -> Page[PatientListItem]:
    return patient_service.list_patients(
        db, pagination, search=search, risk_levels=risk_level, unit_name=unit
    )


@router.get(
    "/{patient_id}",
    response_model=PatientDetail,
    summary="Get a patient with ICU stays",
    responses=NOT_FOUND,
)
def get_patient(patient_id: uuid.UUID, db: DbSession) -> PatientDetail:
    return patient_service.get_patient_detail(db, patient_id)


@router.get(
    "/{patient_id}/stays",
    response_model=list[IcuStayRead],
    summary="List a patient's ICU stays",
    responses=NOT_FOUND,
)
def list_patient_stays(patient_id: uuid.UUID, db: DbSession) -> list[IcuStayRead]:
    return patient_service.list_patient_stays(db, patient_id)


@router.get(
    "/{patient_id}/observations/latest",
    response_model=LatestObservationsResponse,
    summary="Latest observation for each supported type",
    responses=NOT_FOUND,
)
def get_latest_observations(
    patient_id: uuid.UUID, db: DbSession, as_of: AsOf = None
) -> LatestObservationsResponse:
    return observation_service.get_latest_observations(db, patient_id, as_of=as_of)


@router.get(
    "/{patient_id}/data-quality/latest",
    response_model=LatestDataQualityResponse,
    summary="Latest data-quality assessment",
    responses=NOT_FOUND,
)
def get_latest_data_quality(
    patient_id: uuid.UUID, db: DbSession, as_of: AsOf = None
) -> LatestDataQualityResponse:
    return assessment_service.get_latest_data_quality(db, patient_id, as_of=as_of)


@router.get(
    "/{patient_id}/risk/latest",
    response_model=LatestRiskAssessmentResponse,
    summary="Latest risk assessment",
    responses=NOT_FOUND,
)
def get_latest_risk(
    patient_id: uuid.UUID, db: DbSession, as_of: AsOf = None
) -> LatestRiskAssessmentResponse:
    return assessment_service.get_latest_risk(db, patient_id, as_of=as_of)
