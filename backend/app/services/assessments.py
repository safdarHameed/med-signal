"""Retrieval of stored data-quality and risk assessments.

These functions only read assessments produced elsewhere; they do not compute
data quality or clinical risk.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DataQualityAssessment, RiskAssessment
from app.schemas.clinical import (
    DataQualityAssessmentRead,
    LatestDataQualityResponse,
    LatestRiskAssessmentResponse,
    RiskAssessmentRead,
)
from app.services.patients import get_patient_or_404


def get_latest_data_quality(
    session: Session, patient_id: uuid.UUID, *, as_of: datetime | None = None
) -> LatestDataQualityResponse:
    get_patient_or_404(session, patient_id)
    stmt = (
        select(DataQualityAssessment)
        .where(DataQualityAssessment.patient_id == patient_id)
        .order_by(
            DataQualityAssessment.assessment_time.desc(),
            DataQualityAssessment.created_at.desc(),
        )
        .limit(1)
    )
    if as_of is not None:
        stmt = stmt.where(DataQualityAssessment.assessment_time <= as_of)
    assessment = session.scalar(stmt)
    return LatestDataQualityResponse(
        patient_id=patient_id,
        as_of=as_of,
        assessment=DataQualityAssessmentRead.model_validate(assessment) if assessment else None,
    )


def get_latest_risk(
    session: Session, patient_id: uuid.UUID, *, as_of: datetime | None = None
) -> LatestRiskAssessmentResponse:
    get_patient_or_404(session, patient_id)
    stmt = (
        select(RiskAssessment)
        .where(RiskAssessment.patient_id == patient_id)
        .order_by(RiskAssessment.assessment_time.desc(), RiskAssessment.created_at.desc())
        .limit(1)
    )
    if as_of is not None:
        stmt = stmt.where(RiskAssessment.assessment_time <= as_of)
    assessment = session.scalar(stmt)
    return LatestRiskAssessmentResponse(
        patient_id=patient_id,
        as_of=as_of,
        assessment=RiskAssessmentRead.model_validate(assessment) if assessment else None,
    )
