"""Patient and ICU stay retrieval."""

import uuid

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.core.errors import NotFoundError
from app.models import IcuStay, Patient, RiskAssessment
from app.models.enums import RiskLevel
from app.schemas.clinical import (
    IcuStayRead,
    PatientDetail,
    PatientListItem,
    RiskSummary,
)
from app.schemas.common import Page, PaginationParams
from app.services.pagination import count_rows, escape_like


def _latest_stay_subquery() -> Select[tuple[IcuStay]]:
    """Most recent stay per patient (by admission time)."""
    return (
        select(IcuStay)
        .distinct(IcuStay.patient_id)
        .order_by(IcuStay.patient_id, IcuStay.admission_time.desc(), IcuStay.id)
    )


def _latest_risk_subquery() -> Select[tuple[RiskAssessment]]:
    """Most recent risk assessment per patient (ties broken by creation time)."""
    return (
        select(RiskAssessment)
        .distinct(RiskAssessment.patient_id)
        .order_by(
            RiskAssessment.patient_id,
            RiskAssessment.assessment_time.desc(),
            RiskAssessment.created_at.desc(),
        )
    )


def list_patients(
    session: Session,
    params: PaginationParams,
    *,
    search: str | None = None,
    risk_levels: list[RiskLevel] | None = None,
    unit_name: str | None = None,
) -> Page[PatientListItem]:
    """List patients with their latest stay and latest risk assessment.

    Filters:
      * ``search``      - case-insensitive substring of patient or display identifier.
      * ``risk_levels`` - patient's *latest* risk assessment has one of these levels
        (patients without assessments are excluded when this filter is used).
      * ``unit_name``   - case-insensitive exact match on the patient's *latest* stay unit.
    """
    latest_stay = aliased(IcuStay, _latest_stay_subquery().subquery("latest_stay"))
    latest_risk = aliased(RiskAssessment, _latest_risk_subquery().subquery("latest_risk"))

    stmt = (
        select(Patient, latest_stay, latest_risk)
        .outerjoin(latest_stay, latest_stay.patient_id == Patient.id)
        .outerjoin(latest_risk, latest_risk.patient_id == Patient.id)
    )
    if search and search.strip():
        pattern = f"%{escape_like(search.strip())}%"
        stmt = stmt.where(
            or_(
                Patient.patient_identifier.ilike(pattern, escape="\\"),
                Patient.display_identifier.ilike(pattern, escape="\\"),
            )
        )
    if risk_levels:
        stmt = stmt.where(latest_risk.risk_level.in_(risk_levels))
    if unit_name and unit_name.strip():
        stmt = stmt.where(func.lower(latest_stay.unit_name) == unit_name.strip().lower())

    total = count_rows(session, stmt)
    rows = session.execute(
        stmt.order_by(Patient.display_identifier, Patient.id)
        .limit(params.page_size)
        .offset(params.offset)
    ).all()

    items = [
        PatientListItem(
            id=patient.id,
            patient_identifier=patient.patient_identifier,
            display_identifier=patient.display_identifier,
            source_dataset=patient.source_dataset,
            created_at=patient.created_at,
            updated_at=patient.updated_at,
            latest_stay=IcuStayRead.model_validate(stay) if stay else None,
            latest_risk=RiskSummary.model_validate(risk) if risk else None,
        )
        for patient, stay, risk in rows
    ]
    return Page.build(items, total=total, params=params)


def get_patient_or_404(session: Session, patient_id: uuid.UUID) -> Patient:
    patient = session.get(Patient, patient_id)
    if patient is None:
        raise NotFoundError(f"Patient {patient_id} was not found.")
    return patient


def get_patient_detail(session: Session, patient_id: uuid.UUID) -> PatientDetail:
    patient = session.scalar(
        select(Patient).where(Patient.id == patient_id).options(selectinload(Patient.stays))
    )
    if patient is None:
        raise NotFoundError(f"Patient {patient_id} was not found.")
    stays = [IcuStayRead.model_validate(s) for s in patient.stays]
    return PatientDetail(
        id=patient.id,
        patient_identifier=patient.patient_identifier,
        display_identifier=patient.display_identifier,
        source_dataset=patient.source_dataset,
        created_at=patient.created_at,
        updated_at=patient.updated_at,
        latest_stay=stays[0] if stays else None,
        stays=stays,
    )


def list_patient_stays(session: Session, patient_id: uuid.UUID) -> list[IcuStayRead]:
    get_patient_or_404(session, patient_id)
    stays = session.scalars(
        select(IcuStay)
        .where(IcuStay.patient_id == patient_id)
        .order_by(IcuStay.admission_time.desc(), IcuStay.id)
    ).all()
    return [IcuStayRead.model_validate(s) for s in stays]


def get_stay_or_404(session: Session, stay_id: uuid.UUID) -> IcuStay:
    stay = session.get(IcuStay, stay_id)
    if stay is None:
        raise NotFoundError(f"ICU stay {stay_id} was not found.")
    return stay
