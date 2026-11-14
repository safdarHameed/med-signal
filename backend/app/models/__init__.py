"""ORM models.

Every model module is imported here so that ``Base.metadata`` is fully
populated for Alembic autogeneration.
"""

from app.db.base import Base
from app.models.alert import Alert, AlertEvent
from app.models.assessment import (
    DataQualityAssessment,
    RiskAssessment,
    data_quality_assessment_observations,
)
from app.models.fhir import FhirResourceReceipt, FhirSyncRun
from app.models.observation import Observation
from app.models.patient import IcuStay, Patient
from app.models.treatment import TreatmentEvent

__all__ = [
    "Alert",
    "AlertEvent",
    "Base",
    "DataQualityAssessment",
    "FhirResourceReceipt",
    "FhirSyncRun",
    "IcuStay",
    "Observation",
    "Patient",
    "RiskAssessment",
    "TreatmentEvent",
    "data_quality_assessment_observations",
]
